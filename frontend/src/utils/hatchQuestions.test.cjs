// Run: node src/utils/hatchQuestions.test.cjs
// "What is this hatching?": one question for a hatching on many places. It counts once, what it covers is not asked again, and its answer goes the way
// of every other answer (one line of taps, kept on the device, the second of two people told).
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const H = loadEsm('src/utils/hatchQuestions.js');
const A = loadEsm('src/utils/problemAnswers.js');
const T = loadEsm('src/utils/planTools.js');
const read = (p) => fs.readFileSync(path.join(__dirname, '..', '..', p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const eq = (a, b, label) => ok(JSON.stringify(a) === JSON.stringify(b), `${label}${JSON.stringify(a) === JSON.stringify(b) ? '' : ` (got ${JSON.stringify(a)})`}`);
const wait = (ms = 0) => new Promise((r) => { setTimeout(r, ms); });
const until = async (f) => { for (let k = 0; k < 600 && !f(); k++) await wait(5); };

const Q = (id, more = {}) => ({ id, track: 'filed', style: 'x', title: 'diagonal hatching with dashed edges', question: 'What does this hatching mean?', sheets: ['S-1', 'S-2'], count: 5, places: [], hint: 'It lies on walls of S-3.',
  answers: [['below', 'Concrete wall below'], ['here', 'Concrete wall on this floor'], ['not', 'Not concrete'], ['not_sure', 'Not sure']].map(([value, label]) => ({ value, label })),
  legend: { sheet: 'S-0', words: 'NEW WALL', box: [0, 0, 1, 1] }, geometry_hash: `g-${id}`, number: 1, of: 2, answer: null, provenance: null, rev: 0, evidence_hash: `${id}@0`, ...more });
const crop = { page_id: 'x', box: [0, 0, 9, 9] };
const row = (id, more) => ({ id, what: 'Shape: floor 2', why: 'y', track: 'filed', crosses: true, shown: `s-${id}`, crop, ...more });
const C = T.normalizeClash({ status: 'ready', summary: {}, items: [{ id: 'e', status: 'flag', track: 'filed', title: 'Place e', shown: 's-e', crop }], hatch_asked: [{ id: 'h1', track: 'filed' }, { id: 'h2', track: 'filed' }, { id: 'h9', track: 'post_co' }],
  not_checked: [row('u1', { hatch_questions: ['h1'], places: 3 }), row('u2', { hatch_questions: ['h1', 'h2'] }), row('u3', { hatch_questions: ['h1'], crosses: false }), row('u4'), row('u5', { hatch_questions: ['gone'] })] });
const D = H.normalizeHatch({ state: 'ready', questions: [Q('h1', { places: [{}, {}, {}] }), Q('h2', { sheets: ['S-1'], count: 1, hint: null, legend: null }), Q('h9', { track: 'post_co' })] });

// ── counted once ──
eq(A.tally(C, 'filed', {}), { total: 5, answered: 0, open: 5 }, 'one place, two questions, and the two lines no question stands for');
eq(A.tally(C, 'filed', { h1: { rev: 1, answer: 'below' } }), { total: 5, answered: 1, open: 4 }, 'one answer is one, whatever it covers');
eq(A.tally(C, 'filed', { u1: { rev: 1, answer: 'real_problem' } }), { total: 5, answered: 0, open: 5 }, 'a covered line is not counted a second time');
eq(A.tally(C, 'post_co', {}), { total: 1, answered: 0, open: 1 }, 'the other set has its own');
eq(A.tally(T.normalizeClash({ status: 'ready', items: [], not_checked: [row('u1', { hatch_questions: ['h1'] })] }), 'filed', {}).total, 1, 'a list that names no question keeps its own buttons');
eq([T.openPlaces(C, 'filed'), T.openPlaces(C, 'post_co')], [4, 1], 'the card counts as the list does: a question once, what it covers not beside it');
const parts = H.hatchFor(C, D, 'filed');
eq(parts.lines.map((l) => [l.id, l.covers.map((c) => c.id)]), [['h1', ['u1', 'u2', 'u3']], ['h2', []]], 'every covered line stands under one question, once');
eq([parts.alone.map((p) => p.id), parts.left.map((p) => p.id)], [['u4', 'u5'], []], 'the others are asked on their own');
const down = H.hatchFor(C, null, 'filed');
eq([down.lines.length, down.alone.map((p) => p.id), down.left.map((p) => p.id)], [0, ['u4', 'u5'], ['u1', 'u2', 'u3']], 'when the questions do not load no line is lost');
eq(H.hatchFor(T.normalizeClash({ status: 'ready', items: [] }), null, 'filed'), { asked: 0, lines: [], alone: [], left: [] }, 'none: nothing');

ok(C.unreadPlaces.every((p) => !p.hatch) && parts.lines.every((l) => l.hatch === true), 'an area is never taken for a question');

// ── the words ──
const L = parts.lines[0];
eq([L.title, L.place], ['What is this hatching?', 'Diagonal hatching with dashed edges. 5 places on S-1 and S-2.'], 'the question, how many places and on which sheets');
ok(parts.lines[1].place.endsWith('1 place on S-1.'), 'one place is one place');
ok(L.story.join(' ') === 'It lies on walls of S-3. The legend on S-0 prints: "NEW WALL".' && parts.lines[1].story.length === 0, 'the hint and the legend, when there are');
eq(L.choices.map((c) => c.label), ['Concrete wall below', 'Concrete wall on this floor', 'Not concrete', 'Not sure'], 'the four answers as the server words them');
eq([L.pictureKey, parts.lines[1].pictureKey], ['The hatching is inside the red lines. Tap the picture to see 3 of the places and the legend on S-0.', 'The hatching is inside the red lines. Tap the picture to make it bigger.'], 'the picture says what is what in it');
ok(H.sheetWords(['A', 'B', 'C', 'D', 'E', 'F']) === 'A, B, C, D and 2 more drawings', 'many sheets stay one short line');
const S = H.normalizeHatch({ questions: [Q('h1', { answer: 'below', rev: 1, evidence_hash: 'h1@1', provenance: 'answered by Ann, Admin, December 27, 2026' }), Q('h2', { answer: 'not_sure', rev: 1 })] }).said;
ok(S.h1.answer === 'below' && A.saidLine(S.h1) === 'Answered: Concrete wall below' && A.whoLine(S.h1) === 'Answered by Ann, Admin, December 27, 2026', 'what somebody answered, and who');
ok(S.h2.answer === null && S.h2.unsure === true, '"Not sure" leaves the question open');
ok(/next reading of the drawings/.test(H.afterWords('below')) && /The engineer still decides this/.test(H.afterWords('not')) && /stays open/.test(H.afterWords('not_sure')), 'after an answer: when it counts');
ok(H.normalizeHatch(null).questions.length === 0 && H.normalizeHatch({ questions: [null, {}] }).questions.length === 0, 'a body that is not one is no question');

// ── the tap ──
(async () => {
  const server = { h1: { answer: null, rev: 0 } };
  const calls = [];
  let taken = null;
  const now = () => Q('h1', { answer: server.h1.answer, rev: server.h1.rev, evidence_hash: `h1@${server.h1.rev}`, provenance: server.h1.answer ? 'answered by Me, Admin, December 27, 2026' : null });
  const post = async (id, body) => {
    calls.push(body);
    await wait(2);
    if (taken) { server.h1 = { answer: taken, rev: server.h1.rev + 1 }; taken = null; }
    if (body.rev !== server.h1.rev || body.evidence_hash !== `h1@${server.h1.rev}`) throw Object.assign(new Error('409'), { response: { status: 409, data: { detail: { message: 'Ann answered this question since your screen loaded.' } } } });
    server.h1 = { answer: body.answer === 'undo' ? null : body.answer, rev: server.h1.rev + 1 };
    return now();
  };
  const make = () => A.makeSayer({ retryMs: 5, send: (p) => H.sendHatch({ post, list: async () => ({ questions: [now()] }) }, p) });
  let s = make();
  s.fresh(D.said); s.wake();
  s.say([L], { answer: 'below' });
  ok(s.now().h1.answer === 'below' && A.saidLine(s.now().h1) === 'You said: Concrete wall below' && s.now().h1.waiting, 'the tap shows at once');
  s.say([L], { answer: 'not' });                    // a second one before the first is in
  await until(() => !s.waiting());
  eq(calls.map((c) => [c.answer, c.rev, c.evidence_hash]), [['below', 0, 'h1@0'], ['not', 1, 'h1@1']], 'two taps in a row are both taken: the second is sent as an answer to what the first left');
  ok(s.told().length === 0 && s.now().h1.answer === 'not' && s.now().h1.mine, 'and nobody is told anything');
  s.say([L], { undo: true, back: { h1: { ...S.h1, rev: 1 } } });
  ok(s.now().h1.answer === 'below', 'undo shows what was there');
  await until(() => !s.waiting());
  ok(calls[2].answer === 'below' && server.h1.answer === 'below', 'and gives it back at the server');
  s.say([L], { undo: true, back: {} });
  await until(() => !s.waiting());
  ok(calls[3].answer === 'undo' && s.now().h1.answer === null && !s.now().h1.unsure, 'nothing was there: the answer is taken back, and the question is not answered "Not sure"');
  ok(H.normalizeHatch({ questions: [now()] }).said.h1.unsure === false, 'nor when the screen is loaded again');
  s.say([L], { undo: true, back: { h1: { answer: null, unsure: true, rev: 1 } } });
  await until(() => !s.waiting());
  ok(calls[4].answer === 'not_sure' && s.now().h1.unsure, 'a tap after "Not sure" that is undone is "Not sure" again');
  taken = 'here';
  s.say([L], { answer: 'below' });
  await until(() => !s.waiting());
  ok(/^Ann answered/.test(s.told()[0].words) && s.now().h1.answer === 'here', 'the second of two people is told, and sees what the first one said');
  s.say([L], { answer: 'below' });
  await until(() => !s.waiting());
  ok(server.h1.answer === 'below', 'and can still change it');
  s.sleep();
  const plain = [];
  await H.sendHatch({ post: async () => { throw Object.assign(new Error('409'), { response: { status: 409, data: { detail: 'that question is no longer open' } } }); }, list: async () => { throw new Error('x'); } }, { items: [{ id: 'h1', hatch: true }], answer: 'below' })
    .catch((e) => plain.push(e.response.data.detail.message));
  eq(plain, ['This question is not asked any more: the drawings were read again.'], 'a question that is gone says so in plain words');

  // ── the screen ──
  const SCREEN = read('app/projects/[id]/plan-tools.jsx');
  const API = read('src/utils/api.js');
  ok(/hatchQuestions: async \(projectId\)/.test(API) && /hatchCrop: async \(projectId, questionId/.test(API) && /hatchAnswer: async \(projectId, questionId/.test(API), 'the three requests');
  ok(/key: kept\('hatch'\), shape: normalizeHatch/.test(SCREEN), 'kept on the device like the list');
  ok(/The questions about hatching did not load\./.test(SCREEN) && /reloadHatch/.test(SCREEN), 'a failed load says so, with a way to try again');
  console.log(`\n${pass} passed, ${fail} failed`);
  if (fail) process.exit(1);
})();
