// Run: node src/utils/problemAnswers.test.cjs
// Answering the problems to check: the counts, what opens next, and the line of taps (a double tap, no connection, somebody else first).
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const A = loadEsm('src/utils/problemAnswers.js');
const T = loadEsm('src/utils/planTools.js');
const L = loadEsm('src/utils/lastKnown.js', { stubs: { '@react-native-async-storage/async-storage': { __esModule: true, default: {} } } });
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SCREEN = read('app/projects/[id]/plan-tools.jsx');

let pass = 0, fail = 0;
function ok(cond, label) { if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); } }
const eq = (a, b, label) => ok(JSON.stringify(a) === JSON.stringify(b), `${label}${JSON.stringify(a) === JSON.stringify(b) ? '' : ` (got ${JSON.stringify(a)})`}`);
const wait = (ms = 0) => new Promise((r) => { setTimeout(r, ms); });
const until = async (f) => { for (let k = 0; k < 600 && !f(); k++) await wait(5); };      // a busy PC is slow, not wrong

const place = (id, status = 'flag', more = {}) => ({ id, status, track: 'filed', title: `Place ${id}`, place: `Sheet P-1, ${id}.`, floors_text: 'floor 2', shown: `s-${id}`, engineer: status === 'flag', crop: { page_id: 'x', box: [0, 0, 9, 9], marks: [] }, ...more });
const BODY = { status: 'ready', computed_at: '2026-12-26T12:00:00Z', summary: { headline: '6 places need an engineer' }, items: [
  { ...place('line'), title: '4 places in a beam', places: [place('a'), place('b'), place('c'), place('d')] }, place('e'), place('f', 'within_tolerance'), place('z', 'flag', { track: 'post_co' })],
not_checked: [{ id: 'u1', what: 'Concrete the app could not read: floor 2', why: 'x', track: 'filed', crosses: true, places: 2, shown: 's-u1', crop: { page_id: 'x', box: [0, 0, 9, 9] } },
  { id: 'u2', what: 'Shape', why: 'y', track: 'filed', crosses: false, shown: 's-u2', crop: { page_id: 'x', box: [0, 0, 9, 9] } }],
inconsistencies: [{ id: 'n1', track: 'filed', where: 'S-1', note: 'differs', shown: 's-n1' }] };
const C = T.normalizeClash(BODY);
const said = (...ids) => Object.fromEntries(ids.map((i) => [i, { rev: 1, answer: 'real_problem', words: 'Real problem' }]));

// ── the marks of what was shown reach the screen's list ──
ok(C.items[0].places[1].shown === 's-b' && C.unreadPlaces[0].shown === 's-u1' && C.inconsistencies[0].shown === 's-n1', 'every line carries the mark of what it showed');
ok(C.items[1].engineer === true && C.items[2].engineer === false && C.unreadPlaces[0].engineer === true, 'a line says whether the engineer decides; one that does not say is the engineer\'s');

// ── counts ──
eq(A.tally(C, 'filed', {}), { total: 8, answered: 0, open: 8 }, 'counted as the card counts: 4 in the line, 2 alone, 2 the app could not name');
eq(A.tally(C, 'filed', said('a', 'u1')), { total: 8, answered: 3, open: 5 }, 'an unread line that stands for 2 places is 2');
eq(A.tally(C, 'post_co', said('a')), { total: 1, answered: 0, open: 1 }, 'the other set is counted apart');
ok(A.toCheckWords(A.tally(C, 'filed', said('a', 'u1'))) === '5 to check, 3 answered' && A.toCheckWords(A.tally(C, 'filed', {})) === '', '"5 to check, 3 answered", and nothing before the first answer');
ok(A.progressWords(A.tally(C, 'filed', said('a'))) === '1 of 8 answered', '"1 of 8 answered"');
const card = (s) => T.problemsCard({ load: 'ok', clash: C, set: 'filed', finished: true, answered: A.tally(C, 'filed', s) });
ok(card(said('a', 'b')).badge.startsWith('6 to check, 2 answered') && !/answered/.test(card({}).badge), 'the card says both numbers');
ok(card(said('a', 'b', 'c', 'd', 'e', 'f', 'u1')).tone === 'warn' && /0 to check, 8 answered/.test(card(said('a', 'b', 'c', 'd', 'e', 'f', 'u1')).badge), 'all answered is never the green of "all good"');

// ── the open list ──
const mine = T.filterClash(C.items, { track: 'filed' });
eq(A.openItems(mine, {}).map((i) => i.id), ['line', 'e', 'f'], 'nothing answered: the whole list');
const left = A.openItems(mine, said('a', 'e'));
ok(left.length === 2 && left[0].places.length === 3 && left[0].of === 4, 'an answered place leaves its line, and the line says how many it had');
eq(A.openItems(mine, said('a', 'b', 'c', 'd')).map((i) => i.id), ['e', 'f'], 'a line goes when all of its places are answered');
eq(A.answeredItems(mine, said('a', 'e')).map((i) => i.id), ['a', 'e'], 'and they are all under Answered');
ok(A.answeredItems(mine, said('a', 'e')).length + T.everyPlace(A.openItems(mine, said('a', 'e'))).length === T.everyPlace(mine).length, 'none is lost between the two');
const order = A.openOrder(mine);
eq(A.nextAfter(order, ['a']), { id: 'b', line: 'line' }, 'the next one of the same line opens');
eq(A.nextAfter(order, ['a', 'b', 'c', 'd']), { id: 'e', line: 'e' }, 'after the whole line the next line');
eq(A.nextAfter(order, ['f']), { id: 'a', line: 'line' }, 'after the last one the first that is still open');
ok(A.nextAfter(A.openOrder([mine[1]]), ['e']) === null, 'none left: none opens');

// ── words ──
ok(A.askWords(1) === 'What is it?' && A.askWords(4) === 'What are these 4 places?', 'the question');
ok(A.saidLine({ answer: 'not_a_problem', words: 'Not a problem', mine: true }) === 'You said: Not a problem' && A.saidLine({ answer: 'real_problem', words: 'Real problem', by: 'Ann' }) === 'Ann said: Real problem', 'who said what');
ok(!/\bsafe\b|all good|no problems/i.test(read('src/components/ProblemAnswers.jsx').replace(/\/\/.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, '')), 'the screen never says a place is safe');
const N = A.normalizeSaid({ answers: { a: { rev: 2, answer: null, before: { said: 'You answered this before the drawings changed: Not a problem (Ann, Dec 27)', note: '' } } }, answers_kept: [{ answer: 'real_problem', title: 'Gone', by: 'Ann' }], answers_unread: true });
ok(N.said.a.answer === null && /before the drawings changed/.test(N.said.a.before.said) && N.kept[0].words === 'Real problem' && N.unread, 'an answer from before the drawings changed leaves the place open and is said');

// ── the taps on their way ──
const item = C.items[1];
const netErr = () => Object.assign(new Error('no net'), { request: {} });
const httpErr = (status, detail) => Object.assign(new Error(String(status)), { response: { status, data: { detail } } });
const good = (p) => ({ answers: Object.fromEntries(p.items.map((i) => [i.id, { rev: i.rev + 1, answer: p.answer, note: p.note || '', mine: true, by: 'Ann', day: 'Dec 27' }])), conflicts: {} });
(async () => {
  {
    const sent = []; let busy = 0; let most = 0;
    const s = A.makeSayer({ send: async (p) => { busy += 1; most = Math.max(most, busy); await wait(5); busy -= 1; sent.push(p); return good(p); } });
    s.wake();
    s.say([item], { answer: 'not_a_problem' });
    ok(A.isAnswered(s.now(), item) && s.now().e.words === 'Not a problem' && s.now().e.engineer === A.STILL, 'a tap shows at once, before the server has it, and says the engineer still decides');
    s.say([item], { answer: 'not_a_problem' });
    s.say([C.items[2]], { answer: 'ask_engineer' });
    await until(() => s.waiting() === 0);
    ok(most === 1 && sent.length === 3 && s.waiting() === 0 && s.told().length === 0, 'taps are sent one after the other, never two at once, and a second tap is no error');
    ok(s.now().e.answer === 'not_a_problem' && s.now().e.day === 'Dec 27', 'then the server\'s word stands');
    s.say([item], { undo: true, back: {} });
    ok(!A.isAnswered(s.now(), item), 'an undo shows at once');
    s.sleep();
  }
  {
    let net = false; const kept = []; const sent = [];
    const keep = { read: async () => [], write: (q) => kept.push(JSON.parse(JSON.stringify(q))) };
    const s = A.makeSayer({ send: async (p) => { if (!net) throw netErr(); sent.push(p); return good(p); }, keep, retryMs: 15 });
    s.wake(); await wait(1);
    s.say([item], { answer: 'real_problem', note: 'Closet' });
    await wait(5);
    ok(s.trouble() === 'offline' && s.waiting() === 1 && A.isAnswered(s.now(), item) && kept[kept.length - 1][0].answer === 'real_problem', 'no connection: said so, the tap stays on the screen and on the device');
    net = true; await wait(40);
    ok(sent.length === 1 && s.trouble() === '' && s.waiting() === 0 && kept[kept.length - 1].length === 0 && sent[0].note === 'Closet', 'back online it is sent by itself');
    s.sleep();
    const later = [];
    const t = A.makeSayer({ send: async (p) => { later.push(p); return good(p); }, keep: { read: async () => kept.find((q) => q.length), write: () => {} } });
    await t.wake(); await wait(5);
    ok(later.length === 1 && later[0].answer === 'real_problem' && A.isAnswered(t.now(), item), 'the app was closed in between: it is sent on the next visit');
    t.sleep();
  }
  {
    const s = A.makeSayer({ send: async () => { throw httpErr(409, { message: 'Ann answered this just before you: Real problem.', conflicts: { e: 'Ann answered this just before you: Real problem.' }, answers: { e: { rev: 1, answer: 'real_problem', by: 'Ann' } } }); } });
    s.wake(); s.say([item], { answer: 'not_a_problem' }); await wait(5);
    ok(s.waiting() === 0 && /Ann answered this/.test(s.told()[0].words) && s.now().e.answer === 'real_problem' && s.now().e.by === 'Ann', 'somebody else was first: he is named, his answer is shown');
    s.say([item], { answer: 'not_a_problem' });
    ok(s.told().length === 0, 'answering again takes the notice away');
    s.sleep();
  }
  {
    let n = 0;
    const s = A.makeSayer({ send: async (p) => { n += 1; if (n === 1) throw httpErr(403, 'no'); return good(p); } });
    s.wake(); s.say([item], { answer: 'real_problem' }); await wait(5);
    ok(s.waiting() === 0 && /not saved/.test(s.told()[0].words) && !A.isAnswered(s.now(), item), 'one that is refused is taken back and said');
    s.fresh({ e: { rev: 4, answer: 'ask_engineer' } });
    ok(s.now().e.rev === 4, 'the newer answer stands when the list comes again');
    s.sleep();
    s.say([item], { answer: 'real_problem' }); await wait(5);
    ok(n === 1 && s.waiting() === 1, 'nothing is sent once the page is left: the next person on this phone never answers in this one\'s name');
  }
  // ── told once ──
  {
    const t = A.toldTogether([{ id: 'a', words: 'x' }, { id: 'b', words: 'x' }, { id: 'c', words: 'y' }]);
    ok(t.length === 2 && t[0].words === '2 places: x' && t[0].ids.join() === 'a,b' && t[1].words === 'y', 'one tap that came second at many places is told once');
  }
  ok(/This is one of the \$\{item\.places\.length\} places/.test(SCREEN), 'a line of several places shows one of them over its question');
  // ── a line of more places than the server takes at once ──
  {
    const sent = []; let settled = 0;
    const s = A.makeSayer({ send: async (p) => { sent.push(p); return { answers: Object.fromEntries(p.items.map((x) => [x.id, { answer: p.answer, rev: 1, mine: true, words: 'x' }])), conflicts: {} }; }, onSettled: () => { settled += 1; } });
    const many = Array.from({ length: 1201 }, (_, n) => place(`m${n}`));
    await s.wake(); s.say(many, { answer: 'real_problem' });
    ok(many.every((x) => A.isAnswered(s.now(), x)), 'all 1,201 places read as answered at once');
    await until(() => settled);
    eq(sent.map((p) => p.items.length), [500, 500, 201], 'they go in parts the server takes');
    eq([new Set(sent.flatMap((p) => p.items.map((x) => x.id))).size, settled, s.waiting()], [1201, 1, 0], 'every place once, and the list is asked for again once');
    ok(new RegExp(`class ClashAnswer\\(BaseModel\\):\\s+items: List\\[ClashAnswerPlace\\] = Field\\(min_length=1, max_length=${A.AT_ONCE}\\)`).test(read('../backend/server.py')), 'the server takes that many');
  }
  // ── the last visit ──
  const prev = L.showLast(null, { data: { status: 'ready', items: [1], answers: {}, summary: { headline: 'x' } }, at: 5 });
  ok(!L.showFresh(prev, { status: 'ready', items: [1], answers: { a: { rev: 1 } }, answers_kept: [], summary: { headline: 'x', answered_line: '1' } }).changed, 'an answer is not a change of the drawings\' list');
  ok(L.showFresh(prev, { status: 'ready', items: [2], answers: {}, summary: { headline: 'x' } }).changed === true, 'a real change still is');
  // ── the screen is wired ──
  ok(/useProblemAnswers\(/.test(SCREEN) && /<AnswerBox/.test(SCREEN) && /`Answered \(\$\{/.test(SCREEN), 'the screen asks, and keeps the answered ones in a section of their own');
  ok(/clashAnswer: async \(projectId, press\)/.test(read('src/utils/api.js')), 'the answer has its request');
  ok(/bv_say:/.test(read('src/hooks/useProblemAnswers.js')) && /\$\{who\}/.test(read('src/hooks/useProblemAnswers.js')), 'what waits on the device belongs to one person');
  console.log(`\n${pass} passed, ${fail} failed`);
  if (fail) process.exit(1);
})();
