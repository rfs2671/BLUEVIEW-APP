// Run: node src/utils/planQuestionsWayIn.test.cjs
// Every open question has a way in (wall questions too), and answered ones can still be seen, with who answered.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/planQuestions.js');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
function section(label, fn) { try { fn(); } catch (e) { ok(false, `${label}: ${e.message}`); } }

const nothing = { state: 'none', questions: [], summary: {} };
const wall = (answer, who = '') => ({ kind: 'wall_confirm', id: `w${who}${answer}`, group_id: 'walls', spot_id: `w${who}${answer}`, answer, answered_by: who });
const walls = (...q) => ({ state: 'ready', questions: q });

section('wall questions only', () => {
  const box = M.bannerFor(nothing, { questions: [] }, walls(wall(null), wall(null), wall(null)));
  ok(box && box.words === '3 quick questions about walls' && box.button === 'Answer the questions' && box.primary, 'wall questions only: there is a button to tap');
  ok(M.bannerFor(nothing, null, walls(wall(null))).words === '1 quick question about walls', 'one is one');
});
section('every kind together', () => {
  const spot = { state: 'ready', questions: [{ kind: 'spot', answer: null }], summary: { open: 2, banner: '2 quick questions would finish X' } };
  const box = M.bannerFor(spot, { questions: [{ kind: 'deck_height', answer: null }] }, walls(wall(null), wall('yes', 'Ann')));
  ok(box && box.words === '4 quick questions to answer' && box.primary, 'every open kind is counted');
  const waiting = M.bannerFor({ state: 'needs_prepare', questions: [], summary: {} }, null, walls(wall(null)));
  ok(waiting.words === '1 quick question about walls', 'tags still to be prepared do not hide the walls');
  const opened = M.mergeWalls(M.mergeDeck({ state: 'needs_prepare', questions: [], summary: {} }, { questions: [] }), walls(wall(null)));
  ok(opened.state === 'ready' && opened.questions.length === 1, 'and the screen opens on them');
});
section('all answered', () => {
  const spot = { state: 'done', questions: [], summary: {}, answered: [{ kind: 'spot', group_id: 'g', spot_id: 's', answer: 'yes', answered_by: 'Bo Ray' }] };
  const box = M.bannerFor(spot, { questions: [] }, walls(wall('yes', 'Ann Lee')));
  ok(box && box.button === 'See or change your answers' && !box.primary, 'the way back in stays');
  ok(box.small === 'Answered by Bo Ray and Ann Lee.', 'it says who answered');
  const rows = M.answeredRows(M.mergeWalls(spot, walls(wall('yes', 'Ann Lee'), wall(null))));
  ok(rows.length === 2 && rows.every((r) => r.answer), 'the answered ones, tags included, not the open one');
  ok(M.answerWords(rows.find((r) => r.kind === 'wall_confirm')) === 'Yes, by Ann Lee', 'each says the answer and who');
  ok(M.answerWords({ kind: 'deck_height', answer: 'not_sure', answered_by: 'Bo' }) === 'Not sure, by Bo', 'a height left unsure');
});
section('wired', () => {
  const banner = read('src/components/PlanQuestionsBanner.jsx');
  ok(/wallQuestions\(projectId\)/.test(banner) && /bannerFor\(data\.spot, data\.deck, data\.walls\)/.test(banner), 'the box reads the wall questions too');
  const screen = read('app/projects/[id]/plan-questions.jsx');
  ok(/answeredRows\(data\)/.test(screen) && /See or change your answers/.test(screen) && /answerWords\(/.test(screen), 'the finished screen lists the answers to change');
  ok(/\{q\.question \|\| q\.where\}/.test(screen), 'each row says what was asked, not only where');
});

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
