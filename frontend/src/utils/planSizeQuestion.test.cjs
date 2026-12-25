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
ok(/sizeRows\(q, stacked\)/.test(screen) && /<AskedArchitect/.test(screen) && /<AnsweredSizes data=\{chosen\} waiting=\{waitingOf\(questions\)\}/.test(screen) && /withPicked\(next, i, choice\)/.test(screen), 'the screen draws the rows and keeps the tap');

// ── a second tap of the same finger, and the list of other places ──
// (one wait for every question and every screen between them: `useSettled`, and `tooSoon()` read at the tap itself)
ok(P.SETTLE_MS === 700 && /const tooSoon = useCallback\(\(\) => Date\.now\(\) - came\.at < SETTLE_MS/.test(screen) && !fs.existsSync(path.join(ROOT, 'src/utils/newQuestionWait.js')), 'an answer counts from 700 ms after its question came up, by one rule');
ok(/const view = asked \? `asked:\$\{asked\.key\}` : finished \? 'end' :/.test(screen), 'the words for the architect and the closing screen are new screens too');
const held = (name) => new RegExp(`const ${name} = useCallback\\([\\s\\S]{0,120}?tooSoon\\(\\)\\) return;`).test(screen);
ok(['finishFollow', 'afterArchitect', 'openSize', 'keepAnswer', 'checkSaved'].every(held) && /const answer = useCallback\(async \(value, sameAs\) => \{[\s\S]{0,400}?settled/.test(screen), 'every button that answers or leaves a new screen waits');
ok(/'Hide the places' : q\.also_line/.test(screen) && /alsoKey = q \? q\.id \|\| q\.group_id/.test(screen) && /measureLayout\(body/.test(screen), 'the open list says how to close it, and a phone brings it into view');

// ── an answer that was refused, or did not go through, stays on its own question ──
const late = { response: { status: 409, data: { detail: 'Door type D-2 was already saved as 3\'-2" by Ann A, admin, Dec 24. Your answer was not saved. You can change it here.' } } };
ok(M.sizeFailWords(q, late, P.failWords) === late.response.data.detail, 'a late answer is told who saved which size, in the server\'s words');
ok(M.sizeFailWords(q, {}, P.failWords) === 'Door type D-2: the app could not confirm that your answer was saved. Check the internet and tap the button again.'
  && M.sizeFailWords(q, { response: { status: 502, data: '' } }, P.failWords) === M.sizeFailWords(q, {}, P.failWords), 'one with no reply names its door type, and does not say that it was not saved: it may have been');
ok(M.savedNote({ ...q, picked: 'schedule', chosen_by: 'Ann A, admin, Dec 24' }) === 'Saved: 3\'-2", by Ann A, admin, Dec 24.' && M.savedNote(M.withPicked([{ ...q, chosen_by: 'Ann A, admin, Dec 24' }], 0, 'plan:1x36')[0]) === 'Saved: 36".'
  && !/You answered: \$\{sizeQ/.test(screen), 'the note over the buttons names who saved it, never "You answered" of somebody else');
ok(/^Door type D-2: the drawings changed/.test(M.sizeFailWords(q, { response: { status: 409, data: { detail: 'This question changed since it was shown.' } } }, P.failWords))
  && /not a question any more/.test(M.sizeFailWords(q, { response: { status: 409, data: { detail: 'that question is no longer open' } } }, P.failWords))
  && /company admin/.test(M.sizeFailWords(q, { response: { status: 403 } }, P.failWords)), 'and so does every other refusal');
const other = { ...q, group_id: 'g-other', tag: 'D-9' };
const saved = { ...q, answer: 'yes', picked: 'schedule', chosen: 'Door type D-2: 3\'-2"', chosen_by: 'Ann A, admin, Dec 24' };
const now = M.sameQuestion({ state: 'ready', questions: [other], answered_sizes: [saved], summary: {} }, q.group_id, P.dropReadByApp);
ok(now && now.data.questions[now.index].group_id === q.group_id && now.data.questions[now.index].picked === 'schedule', 'the question comes back with the saved answer marked, not the next one');
const open2 = M.sameQuestion({ state: 'ready', questions: [other, q], answered_sizes: [], summary: {} }, q.group_id, P.dropReadByApp);
ok(open2.index === 1 && M.sameQuestion({ questions: [other], answered_sizes: [] }, q.group_id, P.dropReadByApp) === null, 'or as it now stands, or not at all when it is gone');
ok(/setIndex\(now\.index\);\s*setNoteFor\(words, nameOf\(q\)\);/.test(screen) && /setNoteFor\(lostWords\(q, e\.stored\), nameOf\(q\)/.test(screen), 'its message is shown on that question only');

// ── Help, the picture, and lines that agree ──
const zoom = read('src/components/ZoomPicture.jsx');
ok(!/scrollToEnd/.test(screen) && /\{phone \? helpTop : null\}\s*\{sizeQ \? <WaitingWords/.test(screen) && /<Bar share=\{share\} colors=\{colors\} \/>\}\s*\{helpTop\}/.test(screen) && (screen.match(/onPress=\{toggleHelp\}/g) || []).length === 3, 'Help opens at the top of the page, on a phone and on a laptop');
ok(/onRetry=\{image\.state === 'none' \? undefined : \(\) => showPicture\(q\)\}/.test(screen) && /title="Try again" onPress=\{onRetry\}/.test(zoom), 'a picture that did not load can be asked for again');
ok(P.firstZoom(382, 366) === 1.5 && 382 * P.firstZoom(382, 366) >= 1.5 * 366 && P.firstZoom(352, 336) === 1.5 && P.firstZoom(1100, 560) === 1 && P.firstZoom(382, 0) === 1, 'the first Bigger is at least half as big again');
ok(/unsure && !sizeQ/.test(screen) && /changing \? null : <Bar/.test(screen) && M.CHANGING === 'Saved answer' && M.WITH_ARCHITECT === 'With the architect', 'one line about "Not sure", and never "No questions left" over a question');
const { keepSheets } = loadEsm('src/utils/sheetText.js');
ok(keepSheets('Door type D-4. The door schedule says 3\'-2" wide.') === 'Door type D\u20114. The door schedule says 3\'\u20112" wide.' && keepSheets('floor-to-floor, 2019-2020') === 'floor-to-floor, 2019-2020', 'a type name and a size never break at the line\'s end');
const doubtful = { ...q, suggested: null, choices: q.choices.map((c) => ({ ...c, suggested: false })) };
ok(M.sizeRows(doubtful)[0].every((c) => !/Suggested/.test(c.note)) && M.sizeRows(doubtful)[0][0].note === "the schedule's size", 'with a note that cannot be placed no size is called suggested');

// ── a reply that was lost: nothing is called saved until the server has said what is ──
const FAILS = [{}, { response: { status: 500 } }, { response: { status: 502 } }, { response: { status: 409 } }, { response: { status: 403 } }, { response: { status: 422 } }];
ok(JSON.stringify(FAILS.map((e) => !!(M.isLostReply && M.isLostReply(e)))) === '[true,true,true,false,false,false]', 'no reply, or a server that failed, says nothing about what was saved; a refusal does');
const before = { ...q, name: 'Door type D-2', answer: 'yes', picked: 'plan:1x36', chosen_by: 'Ann A, admin, Dec 24' };
const list = [other, before];
const lost = M.afterLost ? M.afterLost(list, q.group_id, null)[1] : before;
ok(lost.unknown && M.savedNote(lost) === '' && M.sizeWords(lost, lost.picked) === '' && (M.afterLost ? M.afterLost(list, q.group_id, null)[0] === other : false), 'when it could not be read, no button is marked and no "Saved" stands there');
const read2 = M.storedSize ? M.storedSize({ questions: [other], answered_sizes: [{ ...before, picked: 'schedule', seen: 's2' }] }, q.group_id) : null;
ok(!!read2 && M.afterLost(list, q.group_id, read2)[1].picked === 'schedule' && M.afterLost(list, q.group_id, read2)[1].seen === 's2' && M.storedSize({ questions: [other] }, q.group_id) === null, 'when it was read, what is really saved is marked');
ok(!!M.lostWords && M.lostWords(before, before) === 'Door type D-2: your answer was not saved. What is saved now: 36", by Ann A, admin, Dec 24. Tap your answer again.'
  && /Nothing is saved yet\./.test(M.lostWords(before, { ...before, picked: null })) && /could not confirm/.test(M.lostWords(before, null)), 'and the words say which of the three it is');
ok(/unknown \? <PlanButton title="See what is saved"[^>]*onPress=\{checkSaved\}[\s\S]{0,80}changing \? <PlanButton title="Keep this answer"/.test(screen) && /now\.mine && now\.picked === verdict/.test(screen), '"Keep this answer" is never offered over an answer that may have changed; an own answer that did arrive is taken as saved');

// ── who asked the architect ──
const byAnn = { ...asked[0], mine: false, waiting_words: 'Ann A, admin, asked the architect on Dec 24. What did the architect say?' };
ok(!!M.waitingTitle && M.waitingTitle(asked[0]) === M.WAITING_TITLE && M.waitingTitle(byAnn) === byAnn.waiting_words && !/You/.test(M.waitingTitle({ ...byAnn, waiting_words: '' })), '"You asked" is said only to the person who asked');
const parts = read('src/components/SizeAnswers.jsx');
ok(/asked=\{!q\.mine\}/.test(parts) && /asked=\{!q\.mine\}/.test(screen) && /What the architect was asked/.test(parts), 'and nobody is told to send again what was sent');
ok(M.sizeFailWords({ ...q, name: "Door type D-2 in the owner's set" }, {}, P.failWords).startsWith("Door type D-2 in the owner's set:"), 'a job with two sets: the message names the set');

// ── each door as it is printed, a size nobody prints, and the closing words ──
const values = (rs) => JSON.stringify(rs.map((r) => r.map((c) => c.value)));
const many = { ...q, choices: [q.choices[0], q.choices[1], { value: 'plan:1x30', text: '30"', small: "the plan's size at 1 door" }, { value: 'each', text: 'Each door as the plan prints it', small: '36" at 3 and 30" at 1' }, ...q.choices.slice(3)] };
ok(values(M.sizeRows(many)) === JSON.stringify([['schedule', 'plan:1x36'], ['plan:1x30'], ['each'], ['architect'], ['not_sure']]), '"Each door as the plan prints it" has a row of its own under the sizes');
const waits = { ...asked[0], mine: false, waiting_words: 'Ann A, admin, asked the architect on Dec 24.', seen: 's1' };
ok(values(M.sizeRows(waits)).includes('["schedule","plan:1x36"],["another"]') && !values(M.sizeRows(q)).includes('another'), 'another size can be given only while the architect is asked');
ok(M.sizeRows(waits).filter((r) => r[0].pinned).length === 2 && /filter\(\(r\) => r\[0\]\.pinned\)/.test(screen), 'and on a phone it stands with the sizes, not under the picture');
ok(M.sizeWords(waits, 'architect') === 'Ask the architect again' && M.sizeWords(waits, 'not_sure') === 'No answer yet' && M.sizeWords(M.withPicked([waits], 0, 'schedule')[0], 'not_sure') === 'Not sure', 'the buttons say what they do before the list is read again');
ok(M.givenSize && M.givenSize(2, 9, 0.5).value === 'other:33.5' && M.givenSize(2, 9, 0.5).text === '2\'-9 1/2"' && M.givenSize(3, 0).text === '3\'-0"' && !M.givenSize(12, 1) && !M.givenSize(null, 4) && !M.givenSize(2, null), 'feet and inches make a size, 12 feet at the most');
const given = M.withPicked([waits], 0, 'other:33.5')[0];
ok(M.sizeRows(given).flat().some((c) => c.value === 'other:33.5' && c.size && c.text === '2\'-9 1/2"') && !M.isWaiting(given) && M.savedNote(given) === 'Saved: 2\'-9 1/2".', 'and it is a button of its own, marked as saved');
const typed = { ...waits, choices: [{ ...waits.choices[0], width_in: 38 }, { ...waits.choices[1], width_in: 36 }, ...waits.choices.slice(2)] };
ok(M.asPrinted && M.asPrinted(typed, 'other:38') === 'schedule' && M.asPrinted(typed, 'other:36') === 'plan:1x36' && M.asPrinted(typed, 'other:33.5') === 'other:33.5' && /answer\(asPrinted\(q, given\)\)/.test(screen), 'a typed size that a sheet prints is that button, not "a size neither sheet prints"');
ok(/<OtherSizePicker[^>]*about=\{q\.about \|\| ''\}/.test(screen) && /\{about \? <Text/.test(read('src/components/OtherSizePicker.jsx')), 'who types the size of the architect sees how many doors it is for');
ok(M.staysAsked(waits, { picked: 'architect', answer: 'not_sure' }, 'not_sure') && !M.staysAsked(q, { picked: 'not_sure' }, 'not_sure') && M.savedWords(waits, { picked: 'architect' }, 'not_sure') === 'Still with the architect.', '"No answer yet" leaves it with the architect, and says so');
ok(/staysAsked\(q, res, choice\) \? next : withPicked\(next, i, choice\)/.test(screen) && /savedWords\(q, res, choice\)/.test(screen), 'the screen keeps who asked');
ok(M.savedWords(q, { words: 'Door type D-2: Ann A already chose 36". It is saved.' }, 'plan:1x36') === 'Door type D-2: Ann A already chose 36". It is saved.' && M.savedWords(q, {}, 'plan:1x36') === 'Saved: 36".', 'the second person to give the same answer is told that it is saved, not that it was lost');
const left = '1 more door type still has two sizes: D-10. See the order list.';
const doneLeft = M.sizeDoneWords({ ...over, sizes_left_out: left });
ok(doneLeft.title === 'Saved. Some sizes are not settled yet.' && doneLeft.body.endsWith(left) && M.sizeDoneWords(over).title === 'All done. Thank you.', 'never "All done" while a type nobody was asked about has two sizes');
ok(M.sizeDoneWords({ questions: unsure, summary: {} }).title === 'Saved. Some sizes are not settled yet.' && M.sizeDoneWords({ questions: [], sizes_left_out: left }).body === left, 'nor over a "Not sure", and the types are named when no question was there at all');
ok(M.byWords({ chosen_by: 'Ann A' }) === 'Chosen by Ann A' && M.byWords({ chosen_by: 'Ann A', from_architect: true }) === 'Saved by Ann A' && M.byWords({}) === '' && /byWords\(q\)/.test(parts), 'the size the architect gave is not said to be the choice of the person who typed it');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
