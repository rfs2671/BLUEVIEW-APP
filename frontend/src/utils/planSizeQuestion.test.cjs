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
ok(JSON.stringify(rows.map((r) => r.map((c) => c.value))) === JSON.stringify([['schedule', 'plan:1x36'], ['frame', 'architect'], ['not_sure']]), 'the sizes side by side first, "Not sure" alone at the end');
ok(rows[0][0].note === "Suggested: the schedule's size" && rows[0][1].note === "the plan's size", 'only the schedule\'s size is suggested, in words');
ok(rows[0].every((c) => c.size) && rows.slice(1).flat().every((c) => !c.size && !c.note), 'the sizes are the big buttons');
const three = { ...q, choices: [...q.choices.slice(0, 2), { value: 'plan:1x30', text: '30"', small: "the plan's size" }, ...q.choices.slice(2)] };
ok(M.sizeRows(three).flat().length === 6 && M.sizeRows(three)[1].length === 1, 'a third printed size has its own button');
ok(M.sizeWords(q, 'schedule') === '3\'-2"' && M.sizeWords(q, 'architect') === 'Ask the architect' && M.sizeWords(q, null) === '', 'the words of the tapped button');
const next = M.withPicked([{ a: 1 }, q], 1, 'plan:1x36');
ok(next[1].picked === 'plan:1x36' && !('picked' in next[0]) && q.picked === null, 'the tapped button is kept on its question only');
ok(!M.isSizeQuestion({ kind: 'spot' }) && !M.isSizeQuestion(null) && M.sizeRows({ kind: 'spot' }).length === 0, 'no other question is one');
ok(M.sizeRows(q, true).every((r) => r.length === 1) && M.sizeRows(q, true).flat().length === 5, 'large letters: every button on its own row');

// ── asked the architect, and changing an answer ──
const asked = M.withPicked([{ ...q, answer: 'not_sure' }], 0, 'architect');
ok(asked[0].waiting === true && M.isWaiting(asked[0]) && !M.isWaiting(M.withPicked(asked, 0, 'plan:1x36')[0]), 'a question put to the architect waits, until a size is given');
ok(M.waitingOf([...asked, q]).length === 1 && M.sizeUnsureWords(asked) === '', 'it is not counted as "Not sure"');
const unsure = [{ ...q, answer: 'not_sure', picked: 'not_sure' }];
ok(M.sizeUnsureWords(unsure) === '1 size left as Not sure. The doors are counted. The size stays "to settle" on the order list.', '"Not sure" about a size never says the doors are not counted');
ok(/^1 size left as Not sure\. The windows are counted\./.test(M.sizeUnsureWords([{ ...unsure[0], question: 'Window type W2. x' }])), 'and says windows for windows');
const chosen = { ...q, answer: 'yes', picked: 'plan:1x36', chosen: 'Door type D-2: 36", 4 doors', chosen_by: 'Ann A' };
const over = { state: 'done', questions: [], answered_sizes: [chosen], summary: { groups: 0 } };
ok(M.answeredSizes(over).length === 1 && M.answeredSizes(null).length === 0 && M.answeredSizes({ answered_sizes: [q] }).length === 0, 'only a chosen size is listed to change');
ok(/The sizes you chose are on the order list\./.test(M.sizeDoneWords(over).body) && !/confirmed by a person/.test(M.sizeDoneWords(over).body), 'the closing words fit a size');
ok(M.sizeDoneWords({ questions: asked, summary: {} }).title === 'Saved. One size is waiting for the architect.', 'and say when one waits for the architect');
ok(!/you chose/.test(M.sizeDoneWords({ questions: unsure, summary: {} }).body), 'and speak of chosen sizes only when one was chosen');
ok(M.sizeDoneWords({ questions: [{ kind: 'spot' }], summary: {} }) === null, 'no size: the other words stand');
const back = M.reopened(over, chosen);
ok(back.state === 'ready' && back.questions.length === 1 && back.questions[0].picked === 'plan:1x36' && M.isAnsweredSize(back.questions[0]), 'a chosen size comes back with its saved answer marked');
ok(M.reopened({ questions: asked }, asked[0]).questions.length === 1, 'one that is on the list already is not there twice');
const P = loadEsm('src/utils/planQuestions.js');
const box = P.bannerFor(over, null);
ok(box && box.words === '1 size chosen by a person' && !box.primary, 'Takeoff & Model keeps a way back to the chosen sizes');
ok(P.bannerFor({ state: 'done', questions: [], summary: {} }, null) === null, 'and says nothing when there are none');
const screen = read('app/projects/[id]/plan-questions.jsx');
ok(/sizeRows\(q, stacked\)/.test(screen) && /<AskedArchitect/.test(screen) && /<AnsweredSizes data=\{data\}/.test(screen) && /withPicked\(next, index, picked\)/.test(screen), 'the screen draws the rows and keeps the tap');

// ── a second tap of the same finger, and the list of other places ──
const W = loadEsm('src/utils/newQuestionWait.js');
const first = W.shownSince(null, 'q1', 1000);
ok(W.tooSoon(first, 1000) && W.tooSoon(first, 1699) && !W.tooSoon(first, 1700), 'an answer counts from 700 ms after its question came up');
ok(W.shownSince(first, 'q1', 5000) === first && !W.tooSoon(W.shownSince(first, 'q1', 5000), 5000), 'the same question on screen is not held back again');
ok(W.tooSoon(W.shownSince(first, 'q2', 5000), 5180), 'the second tap of a double tap does not answer the next question');
ok(!W.tooSoon(null, 5) && !W.tooSoon(first, 10), 'nothing on screen yet, or a clock set back, never blocks an answer');
const held = (name) => new RegExp(`const ${name} = useCallback\\([\\s\\S]{0,120}?tooSoon\\(shown\\.current, Date\\.now\\(\\)\\)`).test(screen);
ok(['answer', 'finishFollow', 'afterArchitect', 'openSize'].every(held), 'every button that answers or leaves a new screen waits');
ok(/'Hide the places' : q\.also_line/.test(screen) && /alsoKey = q \? q\.id \|\| q\.group_id/.test(screen) && /measureLayout\(body/.test(screen), 'the open list says how to close it, and a phone brings it into view');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
