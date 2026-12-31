// Run: node src/utils/planQuestions.test.cjs
// The few questions a person is asked about the drawings: the words, the order they are walked in, and that the
// screen, the banner on Takeoff & Model and the four API calls are wired. (Backend: backend/lib/plan_spot_questions.py.)
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const M = loadEsm('src/utils/planQuestions.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

// ── "3 of 8" ────────────────────────────────────────────────────────────────
ok(M.progressWords(0, 8) === 'Question 1 of 8' && M.progressWords(2, 8) === 'Question 3 of 8', 'the number of the question is 1-based');
ok(M.progressWords(0, 0) === '' && M.progressWords(99, 8) === 'Question 8 of 8', 'nothing to count says nothing; never past the end');
const qs = [{ answer: 'yes' }, { answer: null }, { answer: 'not_sure' }, { answer: null }, { answer: 'no' }];
ok(M.progressShare(qs) === 2 / 5, 'the bar fills with questions answered yes or no (not sure is not finished)');
ok(M.nextOpen(qs, 0) === 1 && M.nextOpen(qs, 2) === 3 && M.nextOpen(qs, 4) === 1, 'the next open question, going round once');
ok(M.nextOpen([{ answer: 'yes' }, { answer: 'not_sure' }], 0) === 1, 'when only "not sure" is left it is asked again');
ok(M.nextOpen([{ answer: 'yes' }, { answer: 'no' }], 0) === -1 && M.nextOpen([], 0) === -1, 'nothing left: -1');
ok(M.unsureCount(qs) === 1, 'how many were left not sure');

// ── the banner on Takeoff & Model ───────────────────────────────────────────
const WORDS = '12 quick questions would finish the D36 and S36 counts for the whole building';
ok(M.bannerWords({ state: 'ready', summary: { open: 12, banner: WORDS } }) === WORDS, 'the banner is the server\'s words: what the answers would really finish');
ok(M.bannerWords({ state: 'ready', summary: { open: 3 } }) === '', 'no promise of its own when the server worded none');
ok(!/finish your counts/.test(M.bannerWords({ state: 'ready', summary: { open: 3, banner: WORDS } })), 'never "finish your counts"');
ok(M.bannerWords({ state: 'done', summary: { open: 0 } }) === '' && M.bannerWords({ state: 'none' }) === '' && M.bannerWords(null) === '',
  'nothing to ask, nothing said');
ok(/need a person/.test(M.bannerWords({ state: 'needs_prepare' })) && /ready/.test(M.bannerWords({ state: 'preparing' })), 'the two waiting states are said');

// ── the wait: honest, never invented ────────────────────────────────────────
ok(/drawing 1 of 5/.test(M.preparingWords({ pages_done: 0, pages_total: 5, seconds_left: null })) && /few minutes/.test(M.preparingWords({ pages_done: 0, pages_total: 5, seconds_left: null })),
  'before one page is done there is no time estimate, only "a few minutes"');
ok(/About 3 minutes left/.test(M.preparingWords({ pages_done: 2, pages_total: 5, seconds_left: 170 })), 'a time left from what the pages read so far took');
ok(/Less than a minute/.test(M.preparingWords({ pages_done: 4, pages_total: 5, seconds_left: 20 })), 'under a minute is said as such');
ok(M.preparingShare({ pages_done: 2, pages_total: 5 }) === 0.4 && M.preparingShare(null) === 0, 'the bar is pages read of pages to read');

// ── no jargon in anything a person reads ────────────────────────────────────
const NEVER = /\b(rows?|stored|computed|glyph|registration|track|post_co|basis|census|refus|hash|payload|OCR)\b/i;
const all = [M.preparingWords({ pages_done: 1, pages_total: 3, seconds_left: 100 }), JSON.stringify(M.doneWords({ summary: { not_asked: [1] } })),
  JSON.stringify(M.NOTHING_TO_ASK), M.SAVE_NOTE, M.failWords({ response: { status: 409 } }), M.failWords({}), M.bannerWords({ state: 'ready', summary: { open: 3, banner: WORDS } })].join(' ');
ok(!NEVER.test(all), 'the words are plain');
ok(/403|company admin/.test(M.failWords({ response: { status: 403 } })) && /not saved/.test(M.failWords({})), 'a refused or failed answer says what happened');

{ // nobody is thanked for answers nobody gave
  const none = M.doneWords({ state: 'done', questions: [], summary: { not_asked: [1, 2] } });
  const some = M.doneWords({ state: 'done', questions: [{ answer: 'yes' }, { answer: null }] });
  ok(!/Thank|Your answers/.test(JSON.stringify(none)) && /^2 counts/.test(none.extra) && !/read every tag/.test(none.body), 'no answer, no thanks, and what could not be asked is said');
  ok(M.doneWords({}).body === M.NOTHING_TO_ASK.body && /Thank you/.test(some.title) && /Your answers are saved/.test(some.body), 'nothing to ask; and thanks for a real answer');
}
// ── wired ───────────────────────────────────────────────────────────────────
const tools = read('app/projects/[id]/plan-tools.jsx');
ok((tools.match(/^import PlanQuestionsBanner /gm) || []).length === 1 && (tools.match(/<PlanQuestionsBanner/g) || []).length === 1, 'Takeoff & Model mounts the banner once (one import, one use)');
ok(/hero\.kind === 'ready' && !\(setRun\.live && run\.step === 'questions'\) \? <PlanQuestionsBanner projectId=\{projectId\} allowed=\{allowed\}( onShown=\{setAskingQuestions\})?( again=\{looks\})? \/>/.test(tools), 'only after the drawings are read, and only for those who may use plan tools');
const api = read('src/utils/api.js');
ok(['spotQuestions', 'spotPrepare', 'spotCrop', 'spotAnswer'].every((n) => api.includes(`${n}: async`)), 'the four calls exist');
ok(/spot-questions\/\$\{encodeURIComponent\(groupId\)\}\/\$\{encodeURIComponent\(spotId\)\}\/answer`,\s*\{ verdict, shown, seen: seen \|\| ''/.test(api), 'an answer is sent as what the button said, the question as shown and what the person saw');
const screen = read('app/projects/[id]/plan-questions.jsx');
ok(/canUsePlanTools\(user\)/.test(screen), 'the screen is for who may use plan tools');
ok(/q\.buttons\.yes/.test(screen) && /q\.buttons\.no/.test(screen) && /q\.buttons\.not_sure/.test(screen) && /big/.test(screen), 'three big buttons: yes, no, not sure');
const zoomSrc = read('src/components/ZoomPicture.jsx');
ok(/resizeMode="contain"/.test(zoomSrc) && /aspectRatio: ratio/.test(zoomSrc), 'the picture is shown whole, not cut');
ok(/Make the picture bigger/.test(zoomSrc) && /title="Bigger"/.test(zoomSrc) && /title="Smaller"/.test(zoomSrc) && /<Modal/.test(zoomSrc), 'tap to zoom: the picture and a plain button open a big view with Bigger / Smaller / Close');
ok(/<ZoomPicture/.test(screen) && /startZoom=\{isFloorQuestion/.test(screen), 'the screen shows every picture through the zoom view; the whole floor opens bigger');
ok(/fontSize: (1[0-5]|[0-9])\b(?!\d)/.test(screen.replace(/fontSize: (1[6-9]|[2-9]\d)/g, '')) === false, 'no word under 16 points');
ok(!/\bsuper\b|\bcp\b/i.test(screen.replace(/\/\/.*$/gm, '')), 'the screen names no role it refuses');
const smoke = read('scripts/smoke-mount.cjs');
ok(smoke.includes("'/projects/p1/plan-questions'") && smoke.includes('spot-questions'), 'the mount smoke executes the screen');

ok(/q\.callout \? <Text/.test(screen), 'a place whose tag text is covered shows the drawing\'s own words beside the picture');

// ── the list after an answer, zoom steps ─────────────────────────────────────
const L = [{ group_id: 'g', kind: 'spot', answer: null }, { group_id: 'g', kind: 'spot', answer: 'yes' }, { group_id: 'g', kind: 'complete', answer: 'yes' }];
ok(M.withAnswer(L, 0, 'yes', false)[0].answer === 'yes' && M.withAnswer(L, 0, 'yes', false)[2].answer === 'yes', 'an answer lands on its own question');
ok(M.withAnswer(L, 0, 'no', true)[2].answer === null, 'a changed spot takes the floor\'s "every tag boxed" answer back');
ok(M.withAnswer(L, 0, 'yes', false, 'yes|u|t')[0].seen === 'yes|u|t' && M.withAnswer(L, 0, 'no', true, 'x')[2].seen === '', 'the answer keeps the version the server saved; a reset floor question is back to unseen');
ok(/someone else answered/i.test(M.failWords({ response: { status: 409, data: { detail: 'someone else answered this since you loaded it' } } })), 'a stale screen is told plainly that someone else answered');
const changed409 = M.failWords({ response: { status: 409, data: { detail: 'the question changed since it was shown' } } });
ok(/not saved/.test(changed409) && !/Going back|drawings may have changed/.test(changed409), 'answers that changed under a floor look are said as that, not as a changed drawing');
ok(/response\.status === 409\) \{[\s\S]{0,420}setFollow\(null\)[\s\S]{0,420}await load\(\{ quiet: true, turn \}\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'the tap step is closed and the list read again when the floor changed under it');
ok(/const again = [^\n]*answersMany\(q\) \|\| \(!isFloorQuestion\(q\) && questions\.some\(isFloorQuestion\)\)/.test(screen) && /if \(again\) \{ await load\(\{ quiet: true, turn \}\); if \(passed\(\)\) return; \}\s*await goOn\(key\);/.test(screen), 'an answer that moves a circle on a floor reads the list again before that floor is looked at');
{ // the list read again can be the very same list: the screen goes on to the next open question, not back to the one just answered
  const same = [{ spot_id: 'a', answer: 'yes' }, { spot_id: 'b', answer: null }, { spot_id: 'c', answer: null }];
  ok(M.nextOpen(same, 0) === 1, 'the question after the one just answered');
}
const apiSrcSeen = read('src/utils/api.js');
ok(/seen: seen \|\| ''/.test(apiSrcSeen) && /seen: m\.seen \|\| ''/.test(apiSrcSeen), 'both answer calls send the version of the question the screen showed');
ok(/spotAnswer\(projectId, q\.group_id, q\.spot_id, verdict, q\.shown, q\.seen, mark\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'the screen sends what the button says, the question it showed and the version it saw');
ok(M.isFloorQuestion(L[2]) && !M.isFloorQuestion(L[0]), 'the last question of a group is the whole-floor one');
ok(M.zoomWidth(375, 2) === 750 && M.nextZoom(1, 1) === 1.5 && M.nextZoom(8, 1) === 12 && M.nextZoom(12, 1) === 12 && M.nextZoom(1, -1) === 1, 'zoom steps stop at both ends');

// ── the deck-height questions (backend lib/plan_deck_height.py): one per floor, after the tag questions ──
const deckQ = [{ kind: 'deck_height', id: 'a', group_id: 'deck', spot_id: 'a', options: [{ id: 'o1' }], answer: null }];
const merged = M.mergeDeck({ state: 'done', questions: [], summary: {} }, { questions: deckQ });
ok(merged.state === 'ready' && merged.questions.length === 1 && merged.questions[0].number === 1 && merged.questions[0].of === 1,
  'a deck question opens the list even when no tag question is left');
ok(M.mergeDeck({ state: 'ready', questions: [{ spot_id: 's' }] }, { questions: deckQ }).questions[1].of === 2, 'it comes after the tag questions and the count includes it');
ok(M.mergeDeck({ state: 'none' }, null).state === 'none' && M.mergeDeck({ state: 'none' }, { questions: [] }).state === 'none', 'no deck list changes nothing');
ok(M.isDeckQuestion(deckQ[0]) && !M.isDeckQuestion({ kind: 'spot' }), 'a deck question is told by its kind');
ok(/deckAnswer\(projectId, q\.id, value, sameAs, q\.evidence, q\.floor_revs\)/.test(read('app/projects/[id]/plan-questions.jsx')) && /deck-height-questions/.test(read('src/utils/api.js')),
  'the screen answers a deck question through its own endpoint');

// ROY'S RULING (2026-12-22): a slab thickness is always confirmed. The proposal question carries the revision it was read at,
// a No reads the list again (those floors are now asked), and a stale answer (409) is told to the person.
ok(/q\.one_figure && choice === 'not_sure'/.test(read('app/projects/[id]/plan-questions.jsx')) && /body\.evidence = evidence/.test(read('src/utils/api.js')) && /body\.floor_revs = floorRevs/.test(read('src/utils/api.js')),
  'a No on a proposed height reads the list again, and an answer echoes what the screen showed');
const said = (code, detail) => M.failWords({ response: { status: 409, data: { code, detail } } });
ok(said('drawings_changed', 'x') === M.DRAWINGS_CHANGED && said('answered_by_other', 'Someone else just answered this. Ann.') === 'Someone else just answered this. Ann.'
  && said('refresh', 'Please close and reopen.') === 'Please close and reopen.' && said(undefined, 'x').startsWith('This question is no longer open'),
  'each refusal has its own words');
ok(M.pictureKey({ group_id: 'g', spot_id: 's', evidence: 'e1' }) !== M.pictureKey({ group_id: 'g', spot_id: 's', evidence: 'e2' }) && /const k = imageKey\(q\);/.test(read('app/projects/[id]/plan-questions.jsx')) && /\$\{q\.id\}:\$\{q\.evidence\}/.test(read('app/projects/[id]/plan-questions.jsx')),
  'a picture is kept for the evidence it was fetched with');
ok(M.imageKey({ group_id: 'g', spot_id: 's' }) === M.pictureKey({ group_id: 'g', spot_id: 's' }) && M.imageKey({ group_id: 'g', spot_id: 's', plan_n: 1 }) !== M.imageKey({ group_id: 'g', spot_id: 's', plan_n: 2 })
  && M.pictureKey({ group_id: 'columns', spot_id: 'c', geometry_hash: 'g', picture_hash: 'd1' }) !== M.pictureKey({ group_id: 'columns', spot_id: 'c', geometry_hash: 'g', picture_hash: 'd2' }),
  'a picture is kept for the plan and the drawings it was cut from (the column question says which by its picture hash)');

// ── no floor is "already worked out": a person always confirms, so the screen has no such card ──
ok(!/SettledHeights|settledRows|SETTLED_/.test(read('app/projects/[id]/plan-questions.jsx')) && !M.settledRows && !M.SETTLED_TITLE, 'the card and its words are gone');
ok(/showUnread/.test(read('app/projects/[id]/plan-questions.jsx')) && /'unread'/.test(read('app/projects/[id]/plan-questions.jsx')), 'an unread structural sheet opens its picture');

// ── "Same as the 2nd floor (9'-8")": a quicker way to answer THIS floor, only for identical choices ──
const opt = (id, label) => ({ id, label });
const D = (floor, labels, extra = {}) => ({ kind: 'deck_height', floor, options: labels.map((l, i) => opt(`o${i + 1}`, l)), answer: null, ...extra });
const two = [D('1st floor', ["9'-8\"", "9'-7 1/2\""], { answer: 'yes', picked_option: 'o1' }), D('2nd floor', ["9'-8\"", "9'-7 1/2\""]), D('3rd floor', ["9'-8\""])];
ok(M.sameAsFor(two, 1).label === "Same as the 1st floor: 9'-8\"" && M.sameAsFor(two, 1).option_id === 'o1' && M.sameAsFor(two, 1).floor === '1st floor',
  'identical choices after a picked floor offer the shortcut, named for that floor and its height');
ok(M.sameAsFor(two, 0) === null && M.sameAsFor(two, 2) === null, 'no shortcut for the first floor, or when the choices differ, or the previous floor is not answered');
ok(M.sameAsFor([two[0], { ...two[1], answer: 'yes' }], 1) === null, 'a floor that is already answered has no shortcut');
const scr = read('app/projects/[id]/plan-questions.jsx');
ok(/answer\(sameAs\.option_id, sameAs\.floor\)/.test(scr) && /deckAnswer\(projectId, q\.id, value, sameAs, q\.evidence, q\.floor_revs\)/.test(scr) && scr.indexOf('sameAs ? (') < scr.indexOf('q.options.map', scr.indexOf('const deckBlock')),
  'the shortcut is a big first button that sends the same choice for this floor, above the full list');

// ── the wall questions (backend lib/plan_wall_confirm.py): one per apartment, "12 of 64 answered" ──
const WQ = (name, answer) => ({ kind: 'wall_confirm', id: `d:apartment:${name}`, group_id: 'walls', spot_id: `d:apartment:${name}`, name, answer, geometry_hash: 'h' });
const wl = [WQ('3M', 'yes'), WQ('5C', null), WQ('2N', 'no'), WQ('2J', 'not_sure')];
ok(M.isWallQuestion(wl[0]) && !M.isWallQuestion({ kind: 'deck_height' }), 'a wall question is told by its kind');
ok(M.wallProgressWords(wl) === '3 of 4 answered' && M.wallProgressShare(wl) === 0.75, 'the walls count on their own: yes, no and not sure are all answered');
ok(M.wallProgressWords([{ kind: 'spot' }]) === '', 'no wall questions says nothing');
const mw = M.mergeWalls({ state: 'ready', questions: [{ spot_id: 's', number: 1, of: 1 }] }, { questions: wl });
ok(mw.questions.length === 5 && mw.questions[0].of === 1 && mw.state === 'ready', 'the walls come after the others and do not renumber them');
ok(M.mergeWalls({ state: 'none' }, null).state === 'none' && M.mergeWalls({ state: 'none' }, { questions: [] }).state === 'none', 'no wall list changes nothing');
ok(/No: only the walls the drawings prove are counted/.test(M.WALL_ANSWER_NOTES.no) && /not confirmed/.test(M.WALL_ANSWER_NOTES.not_sure), 'No and Not sure say what they leave behind');
ok(/wallAnswer\(projectId, q\.id, sent\.answer, q\.geometry_hash, null, versionOf\(q\), sent\.choice\)/.test(scr) && /wall-questions/.test(read('src/utils/api.js')) && /wallCrop\(projectId, q\.id, q\.plan_n \|\| 0\)/.test(read('src/utils/questionsAhead.js')),
  'the screen answers a wall question against the geometry its picture showed, through its own endpoint');

// ONE CARD FOR THE CORRIDOR, STAIRS AND OUTER WALLS OF A SET: a picture for every plan, one Yes for all, a No about the plan it was marked on
const CARD = { ...WQ('core', null), unit: 'core', plans: [{ key: 'a', sheet: 'A-1', name: '1st floor', picture: 'pa' }, { key: 'b', sheet: 'A-2', name: '2nd floor', picture: 'pb' }, { key: 'c', sheet: 'A-3', name: '3rd floor', picture: 'pc' }] };
ok(M.isWallCard(CARD) && !M.isWallCard({ ...CARD, plans: undefined }) && !M.isWallCard({ ...CARD, plans: [CARD.plans[0]] }) && !M.isWallCard({ ...CARD, unit: 'wall_type' }) && !M.isWallCard(KQ0()), 'the card is told by its unit and its plans');
function KQ0() { return { kind: 'count_ringed', unit: 'core', plans: CARD.plans }; }
// A YES IS FOR THE PLANS THAT WERE LOOKED AT (2026-12-31): each with the picture that was up; Yes stays away until it is every one of them
const SEEN = { a: 'pa', c: 'an older picture' };
ok(JSON.stringify(M.cardAbout(CARD, 'yes', SEEN)) === '{"plans":[{"plan":"a","picture":"pa"}]}' && M.cardAbout(CARD, 'not_sure', SEEN) === undefined && M.cardAbout(wl[0], 'yes', SEEN) === undefined, 'a Yes names only the plans whose picture was up, as it is now');
ok(M.lookedWords(CARD, SEEN) === '1 of 3 looked at' && M.nextToLook(CARD, SEEN, 0) === 1 && M.nextToLook(CARD, SEEN, 1) === 2 && M.nextToLook(CARD, SEEN, 2) === 1, '"Next plan" goes to the next one nobody looked at, round the end too');
ok(M.nextToLook(CARD, { ...SEEN, b: 'pb' }, 2) === -1 && !M.allLooked(CARD, { ...SEEN, b: 'pb' }) && M.allLooked(CARD, { a: 'pa', b: 'pb', c: 'pc' }) && M.allLooked(wl[0], {}), 'on the last one Yes takes its place, and waits for its picture; one picture is looked at by itself');
ok(JSON.stringify(M.cardMarks(CARD, { c: [{ x: 0.1, y: 0.2 }], a: [] }, 1)) === '{"marks":[{"plan":"c","taps":[{"x":0.1,"y":0.2}]}]}', 'a No is about the plan the places were tapped on, not the one that is up');
ok(JSON.stringify(M.cardMarks(CARD, {}, 1)) === '{"marks":[{"plan":"b","taps":[]}]}' && M.cardSaveWords(CARD, {}, 1) === 'Save: A-2 isn\'t right', 'with no place tapped it is about the plan on the screen, and the button says which');
ok(M.cardSaveWords(CARD, { a: [1], c: [1, 2] }, 1) === 'Save these 3 places' && M.cardSaveWords(CARD, { a: [1] }, 1) === 'Save this place', 'the button says how many places');
// EACH MARK SAYS WHAT IS WRONG THERE: a wall is missing, or this line isn't a wall; which line is asked where a finger covers two
const PIC = { width: 1000, height: 500, reach: 0.02, walls: [{ key: 'k1', place: 'u', at: [0.1, 0.2, 0.5, 0.21], lf: 12.4, type: 'P1A' }, { key: 'k2', place: 'u', at: [0.5, 0.2, 0.51, 0.8], lf: 30, type: 'type not shown' },
  { key: 'k3', place: 'u', at: [0.6, 0.6, 0.8, 1], turn: 45, long: 0.28, thick: 0.01, lf: 8, type: 'W1' }] };
ok(M.linesUnder({ x: 0.3, y: 0.23 }, PIC).map((w) => w.key).join() === 'k1' && M.linesUnder({ x: 0.5, y: 0.21 }, PIC).length === 2 && M.linesUnder({ x: 0.3, y: 0.5 }, PIC).length === 0 && M.linesUnder({ x: 0.3, y: 0.2 }, {}).length === 0, 'the lines a finger can mean, as the server tells them');
ok(M.linesUnder({ x: 0.7, y: 0.8 }, PIC).map((w) => w.key).join() === 'k3' && M.linesUnder({ x: 0.62, y: 0.95 }, PIC).length === 0, 'a line drawn at an angle is where it is drawn, not all of the box round it');
const T3 = [{ x: 0.3, y: 0.2 }, { x: 0.5, y: 0.21 }];
const mine = M.withPick(T3, 0, 'not_wall', PIC), both = M.withPick(mine, 1, 'not_wall', PIC);
ok(mine[0].wall === 'k1' && M.markDone(mine[0]) && !both[1].wall && !M.markDone(both[1]) && M.markDone(M.withLine(both, 1, 'k2')[1]) && M.markDone(M.withPick(both, 1, 'missing', PIC)[1]) && !M.withPick(mine, 0, 'missing', PIC)[0].wall, 'one line under the finger is taken, of two none is guessed');
ok(M.markAt(T3) === 0 && M.markAt(mine) === 1 && M.markAt(M.withLine(both, 1, 'k2')) === 1 && M.markAt([]) === -1, 'the first mark not finished is asked, else the last one can be changed');
ok(M.markWords(mine, 0, PIC, [5, 6, 7]) === 'This line, 12.4 ft, P1A, comes out of the total on each of floors 5, 6 and 7 (37.2 ft).'
  && M.markWords(mine, 0, PIC, [3]) === 'This line, 12.4 ft, P1A, comes out of the total.', 'a line of a plan for several floors leaves the total of each, and it says so');
ok(/^There is a wall in the list here, 12\.4 ft, P1A: is it the wrong one\? Then press "This line isn't a wall"\.$/.test(M.markWords([{ ...mine[0], says: 'missing', wall: undefined }], 0, PIC))
  && /^A wall is missing there\./.test(M.markWords([{ x: 0.99, y: 0.01, says: 'missing' }], 0, PIC)), 'a wall said to be missing where one stands: that is said at once');
ok(/^No: 1 line is taken out/.test(M.wallNote({ answer: 'no', taken_out: [{ key: 'a' }, { key: 'b', open: true }] })), 'a line that is not found in this reading is not called taken out');
ok(M.lineWords(PIC.walls[0]) === '12.4 ft, P1A' && M.markWords(mine, 0, PIC) === 'This line, 12.4 ft, P1A, comes out of the total.' && /^Which line\?/.test(M.markWords(both, 1, PIC)) && /What is wrong at mark 2\?/.test(M.markWords(mine, 1, PIC)) && /No line/.test(M.markWords(M.withPick([{ x: 0.3, y: 0.5 }], 0, 'not_wall', PIC), 0, PIC)), 'and it is said in plain words, with its length and type');
ok(M.cardUndone(CARD, { a: mine, c: [] }) === 0 && M.cardUndone(CARD, { a: M.withLine(both, 1, 'k2') }) === -1, 'the plan with a mark that is not finished');
ok(JSON.stringify(M.cardMarks(CARD, { c: mine }, 0).marks[0].taps) === '[{"x":0.3,"y":0.2,"says":"not_wall","wall":"k1"},{"x":0.5,"y":0.21}]', 'what is sent is the place, what it says and the line');
ok(/No: 1 line is taken out, and every other wall the drawings prove is counted/.test(M.wallNote({ answer: 'no', taken_out: [{}] })) && M.wallNote({ answer: 'no' }) === M.WALL_ANSWER_NOTES.no && !/walls are missing/.test(M.WALL_ANSWER_NOTES.no), 'a No says what it left behind');
ok(/isWallCard\(q\) \? planToolsAPI\.wallAnswer\(projectId, q\.id, value, q\.geometry_hash, null, versionOf\(q\), null, cardAbout\(q, value, plansSeen\.current\)\)/.test(scr)
  && /if \(isWallCard\(q\) && value === 'no'\) \{[^}]*setNoteFor/.test(scr) && /if \(f\.card && !send\) \{ setFollow\(null\); setNoteFor\(''\); return; \}/.test(scr)
  && /if \(about\) Object\.assign\(body, about\)/.test(read('src/utils/api.js')), 'a No to the card saves nothing before its plan is marked, and there is a way back');

// ── "Is this a column?" (backend lib/plan_column_questions.py): a yes / no question with its own endpoints ──
const CQ = (id, answer) => ({ kind: 'column_confirm', id, group_id: 'columns', spot_id: id, answer, geometry_hash: 'h' });
ok(M.isColumnQuestion(CQ('c1')) && !M.isColumnQuestion({ kind: 'wall_confirm' }), 'a column question is told by its kind');
const mc = M.mergeColumns({ state: 'none', questions: [] }, { questions: [CQ('c1'), CQ('c2', 'yes')] });
ok(mc.state === 'ready' && mc.questions.length === 2, 'column questions make a list to answer');
ok(M.mergeColumns({ state: 'none' }, null).state === 'none' && M.mergeColumns({ state: 'none' }, { questions: [] }).state === 'none', 'no column list changes nothing');
ok(/size is left to be measured/.test(M.COLUMN_ANSWER_NOTES.yes) && /left out/.test(M.COLUMN_ANSWER_NOTES.no), 'Yes and No say what they do to the count');
// "Does every one have a ring?" comes in the column list and goes through its routes, with its own words
const RQ = (id, answer) => ({ kind: 'count_ringed', id, group_id: 'counts', spot_id: id, answer, geometry_hash: 'h', tap: true });
ok(M.isCountQuestion(RQ('r1')) && M.isColumnQuestion(RQ('r1')) && !M.isCountQuestion(CQ('c1')), 'a ring question is told by its kind and belongs to the column list');
ok(M.bannerFor(null, null, { columns: { questions: [RQ('r1', null), RQ('r2', null)] } }).words === '2 quick questions about counts', 'the banner says what they are about');
ok(M.bannerFor(null, null, { columns: { questions: [RQ('r1', null), CQ('c1', null)] } }).words === '2 quick questions about columns and counts', 'and names both kinds');
ok(M.bannerFor(null, null, { columns: { questions: [CQ('c1', null)] } }).words === '1 quick question about columns', 'a column question alone reads as before');
ok(M.pictureKey(RQ('r1')) !== M.pictureKey({ ...RQ('r1'), geometry_hash: 'h2' }), 'with other rings it is another picture');
ok(/rings are the number/.test(M.COUNT_ANSWER_NOTES.yes) && /no number/.test(M.COUNT_ANSWER_NOTES.no), 'Yes and No say what they do to the number');
ok(/columnAnswer\(projectId, q\.id, value, q\.geometry_hash, versionOf\(q\), null, answerPlans\(q\)\)/.test(scr) && /columnCrop\(projectId, q\.id, planKey\(q\)\)/.test(read('src/utils/questionsAhead.js'))
  && M.QUESTION_LISTS.columns === 'columnQuestions' && /listsAhead\(who, projectId\)/.test(scr) && /planToolsAPI\[call\]\(projectId\)/.test(read('src/utils/questionsAhead.js')) && /column-questions/.test(read('src/utils/api.js')),
  'the screen loads, shows and answers a column question against the outline its picture showed, through its own endpoints');
// one question for a kind of thing: one plan first, then its other plans in one last look, turned like the wall plans
const KQ = { ...RQ('k1', null), plans: [{ key: 'h:1', sheet: 'M-1', name: '2nd floor' }, { key: 'h:2', sheet: 'M-2', name: '3rd floor' }] };
ok(M.planKey(KQ) === 'h:1' && M.planKey({ ...KQ, plan_n: 1 }) === 'h:2' && M.planKey({ ...KQ, plan_n: 9 }) === 'h:1' && M.planKey(CQ('c1')) === undefined && M.planKey(RQ('r1')) === undefined, 'the picture asked for is of the plan on the screen');
ok(JSON.stringify(M.answerPlans({ ...KQ, plan_n: 1 })) === '{"plans":["h:1","h:2"],"plan":"h:2"}' && M.answerPlans(CQ('c1')) === undefined, 'an answer says every plan it is about, and the one that was tapped');
ok(M.imageKey(KQ) !== M.imageKey({ ...KQ, plan_n: 1 }) && M.pictureKey(KQ) === M.pictureKey({ ...KQ, plan_n: 1 }), 'each plan has its own picture, and it is one question');
ok(M.stillAsked([RQ('r1', null), { ...KQ, geometry_hash: 'h2' }], KQ) === 1 && M.stillAsked([{ ...KQ, answer: 'yes' }], KQ) === -1 && M.stillAsked(null, KQ) === -1, 'after a Yes the same question comes back for its other plans, until it is answered');
ok(/isCountQuestion\(listed\)\) && listed\.plans/.test(scr) && /const others = isCountQuestion\(q\) && value === 'yes' && !!q\.more_plans;/.test(scr) && /!again && !others && /.test(scr)
  && /taps \? f\.taps : null, answerPlans\(q\)\)/.test(scr) && /last look at the other plans/.test(M.OTHER_PLANS), 'the screen turns its plans, waits for the last look, and says where the places were tapped');

// ── "Are these walls?" (backend lib/plan_layer_questions.py): one yes / no question per layer per set ──
const LQ = (id, answer) => ({ kind: 'layer_confirm', id, group_id: 'layers', spot_id: id, answer, geometry_hash: 'h', layer: 'INT-PTN' });
ok(M.isLayerQuestion(LQ('l1')) && !M.isLayerQuestion(CQ('c1')), 'a layer question is told by its kind');
ok(['legend_conflict', 'stud_width', 'legend_mismatch'].every((k) => M.isLayerQuestion({ kind: k })), 'the wall-legend questions go through the same endpoints');
const ml = M.mergeLayers({ state: 'none', questions: [] }, { questions: [LQ('l1')] });
ok(ml.state === 'ready' && ml.questions.length === 1, 'layer questions make a list to answer');
ok(M.mergeLayers({ state: 'none' }, null).state === 'none' && M.mergeLayers({ state: 'none' }, { questions: [] }).state === 'none', 'no layer list changes nothing');
ok(/read as walls/.test(M.LAYER_ANSWER_NOTES.yes) && /not asked about again/.test(M.LAYER_ANSWER_NOTES.no) && /unconfirmed/.test(M.LAYER_ANSWER_NOTES.not_sure),
  'each answer says what it does to the walls');
ok(/layerAnswer\(projectId, q\.id, sent\.answer, q\.geometry_hash, versionOf\(q\), sent\.choice\)/.test(scr) && /layerCrop\(projectId, q\.id\)/.test(read('src/utils/questionsAhead.js'))
  && M.QUESTION_LISTS.layers === 'layerQuestions' && /layer-questions/.test(read('src/utils/api.js')),
  'the screen loads, shows and answers a layer question through its own endpoints');

// ── walls with no tag, ONE QUESTION PER THICKNESS PER SET (backend lib/plan_layer_questions.THICK): a type is PICKED ──
const TQ = { kind: 'wall_thickness', id: 't1', prefill: null, buttons: { yes: '', no: 'They are different types', not_sure: 'Not sure' },
  choices: [{ value: '2', text: 'All of them are type 2: ...' }, { value: '3', text: 'All of them are type 3: ...' }] };
ok(M.isLayerQuestion(TQ) && M.isThicknessQuestion(TQ) && !M.isThicknessQuestion(LQ('l1')), 'a thickness question goes through the layer endpoints and is told by its kind');
ok(M.thicknessChoices(TQ).map((c) => c.value).join() === '2,3' && M.thicknessChoices({ ...TQ, prefill: '3' }).map((c) => c.value).join() === '3,2',
  'every type offered is a choice; a pre-filled one comes first, none is pre-filled when two share the thickness');
// (one way of picking: the choices of a layer question and of a wall type question are the same buttons, sent by wallSend)
ok(M.typeButtons({ ...TQ, prefill: '3' }).map((b) => b.value).join() === 'type:3,type:2' && M.wallSend('type:3').answer === 'yes' && M.wallSend('type:3').choice === '3'
  && M.holdsAnswer({ ...TQ, answer: 'yes', choice: '3' }, { choice: 'type:3' }) && !M.holdsAnswer({ ...TQ, answer: 'yes', choice: '2' }, { choice: 'type:3' })
  && /^You picked: All of them are type 3/.test(M.typeAnswerNote({ ...TQ, answer: 'yes', choice: '3' }))
  && /layerAnswer\(projectId, q\.id, sent\.answer, q\.geometry_hash, versionOf\(q\), sent\.choice\)/.test(scr) && /onPress=\{\(\) => answer\(b\.value\)\}/.test(scr)
  && /answer\('no'\)/.test(scr) && /choice \? \{ choice \}/.test(read('src/utils/api.js')),
  'a pick is sent as the choice with a yes; "They are different types" is a no');
const TG = { kind: 'tag_wall', id: 'g1', prefill: null, choices: [{ value: 'a|1|h|1', text: 'The wall in red in picture 1' }, { value: 'a|1|v|2', text: 'The wall in red in picture 2' }] };
ok(M.isLayerQuestion(TG) && M.isPickQuestion(TG) && M.isPickQuestion(TQ) && !M.isPickQuestion(LQ('l1')) && !M.isThicknessQuestion(TG),
  'a tag at a junction goes through the layer endpoints and is answered by picking a wall, as a thickness is by a type');
ok(/const thick = isPickQuestion\(q\)/.test(scr), 'the screen shows the choices for both');
// a printed room area nobody could name, or that is printed two ways: the room, or the figure, is picked
for (const kind of ['room_name', 'room_area']) {
  const RQ = { kind, id: 'room-1', prefill: null, choices: [{ value: 'plan', text: '95 sq ft, as on the plan' }, { value: 'table', text: '86 sq ft, as in the apartment table' }], buttons: { no: 'They are two different rooms', not_sure: 'Not sure' } };
  ok(M.isRoomQuestion(RQ) && M.isLayerQuestion(RQ) && M.isPickQuestion(RQ) && !M.isThicknessQuestion(RQ), `${kind} is asked in the same list, by its choices`);
  ok(M.typeButtons(RQ).every((b) => !b.selected) && M.wallSend(M.typeButtons(RQ)[1].value).choice === 'table', `${kind}: nothing is picked for the person, and a tap sends its choice`);
  ok(M.typeAnswerNote({ ...RQ, answer: 'yes', choice: 'plan' }) === 'You picked: 95 sq ft, as on the plan.' && M.typeAnswerNote({ ...RQ, answer: 'no' }) === 'You answered: They are two different rooms.', `${kind}: what was answered is said`);
  ok(M.mergeLayers({ state: 'none', questions: [] }, { questions: [RQ] }).questions.length === 1, `${kind} reaches the screen`);
}
ok(!M.isRoomQuestion(TG) && !M.isRoomQuestion(null) && /isRoomQuestion\(q\) \? q\.alt/.test(scr), 'the picture of a room question is described by its own words');
const TB = { kind: 'wall_between_types', id: 'b1', prefill: null, choices: [{ value: '8', text: 'Type 8' }, { value: '9', text: 'Type 9' }] };
ok(M.isLayerQuestion(TB) && M.isPickQuestion(TB) && !M.isThicknessQuestion(TB),
  'a wall between two tags is a layer question whose type is picked');
ok(/\(q\.evidence \|\| \[\]\)\.map/.test(scr), 'what the other floors tag at the same place is said on the question (evidence, never a pick)');
// (merged with the slab lane: a deck question's laptop choices are its height list and its proposal, in one View)
ok(/typeQ = !!q\.choices && \(wall \|\| thick\)/.test(scr) && /\{under \? null : pickButtons\}/.test(scr) && /const under = phone && \(thick \|\| \(typeQ && low\)\)/.test(scr) && /const pickBlock = under \? \([\s\S]{0,120}\{pickButtons\}/.test(scr) && /\{proposalBlock\}\{pickBlock\}/.test(scr), 'the choices show on a laptop and on a phone');

// a wall question: the picture is on the first screen (a new question scrolls to the top; on a laptop the picture
// sits beside the question; on a phone it is held to half the screen height so the question's first line shows).
ok(/const y = backAt\.current;\s*backAt\.current = 0;[^}]*scrollTo\(\{ y, animated: false \}\);\s*\}, \[q && nameOf\(q\), finished, !!asked\]/.test(screen) && (screen.match(/backAt\.current = mine\.y/g) || []).length === 1, 'a new question starts at the top of the page; only one whose answer was not saved comes back where it stood');
ok(/y: standsAt\(\) \}/.test(screen) && /box && typeof box\.scrollTop === 'number' \? box\.scrollTop : scrolledTo\.current/.test(screen), 'where the page stood is read at the tap: the list tells it a moment late');
ok(/backAt\.current = mine\.y;\s*setIndex\(i\);\s*const its = pictureHere\(qs\[i\]\);\s*if \(its\) setImage\(its\);/.test(screen), 'a question that comes back brings its picture in the same drawing, so the page is tall enough to stand there');
ok(/const side = \(wall \|\| sizeQ \|\| outline \|\| isPickQuestion\(q\)\) && isDesktop/.test(screen) && /const outline = \(isColumnQuestion\(q\) && !isCountQuestion\(q\)\) \|\| isLayerQuestion\(q\);/.test(screen) && /sideBySide/.test(screen), 'a wall question on a laptop shows the picture beside the question');
ok(/maxHeight=\{picHeight\}/.test(screen) && /maxHeight \? \{ maxHeight \}/.test(zoomSrc), 'the picture is held to a share of the screen height');
ok(/onPress=\{\(\) => ready && show\(\)\}/.test(zoomSrc) && /const show = [^\n]*setOpen\(true\)/.test(zoomSrc), 'tapping the picture makes it bigger (with Bigger / Smaller buttons and sliding)');
// ── "Tap the place that is wrong": after a No, can be skipped ──
ok(M.TAP_TITLE === 'Tap the place that is wrong' && /You can skip this/.test(M.TAP_HELP) && !/does not change any count/.test(M.TAP_HELP), 'the follow-up can be skipped, and a line that is no wall does change the count');
const R = M.pictureRect(400, 400, 2);
ok(R.w === 400 && R.h === 200 && R.x === 0 && R.y === 100, 'a wide picture in a square box sits letterboxed in the middle');
const t1 = M.tapFraction(200, 200, 400, 400, 2);
ok(t1 && t1.x === 0.5 && t1.y === 0.5, 'a tap on the middle of the picture is (0.5, 0.5)');
ok(M.tapFraction(200, 50, 400, 400, 2) === null && M.tapFraction(-1, 200, 400, 400, 2) === null, 'a tap beside the picture is not a tap on it');
ok(M.tapFraction(5, 5, 0, 0, 2) === null, 'before the picture is laid out nothing is tapped');
const pos = M.tapPosition({ x: 0.25, y: 0.5 }, 400, 400, 2);
ok(pos.left === 100 && pos.top === 200, 'a stored tap draws where it was made');
let tp = M.toggleTap([], { x: 0.2, y: 0.2 });
tp = M.toggleTap(tp, { x: 0.8, y: 0.8 });
ok(tp.length === 2, 'each tap adds a marker');
ok(M.toggleTap(tp, { x: 0.21, y: 0.2 }).length === 1, 'a tap on a marker takes it away');
let many = [];
for (let i = 0; i < 40; i += 1) many = M.toggleTap(many, { x: (i % 10) / 10, y: Math.floor(i / 10) / 4 });
ok(many.length === M.MAX_TAPS, 'never more than the server accepts');
ok(M.tapWords(0) === 'No places marked yet.' && /^1 place marked/.test(M.tapWords(1)) && /^3 places marked/.test(M.tapWords(3)), 'the count of places in words');
const apiSrc = read('src/utils/api.js');
ok(/missing_taps/.test(apiSrc) && /answer === 'no' && Array\.isArray\(missingTaps\)/.test(apiSrc), 'the taps ride only on a No');
ok(/wallAnswer\(projectId, f\.id, 'no', f\.hash, sentTaps\(f\.taps\), \{ rev: f\.rev, evidence_hash: f\.evidence_hash \}\)/.test(screen) && /finishFollow\(false\)/.test(screen) && /title="Skip"/.test(screen),
  'the screen saves the No first, then offers the taps with a Skip');
ok(/if \(value === 'no' && wallNoAsksWhere\(q\)\)/.test(screen), 'only a No on a wall question goes to the follow-up');
ok(/MARKER = 48/.test(read('src/components/TapPicture.jsx')), 'the markers are big (48pt)');
ok(require('./esmHarness.cjs').loadEsm('src/utils/planQuestions.js').preparingWords({ waiting: 'Your drawings are next.' }) === 'Your drawings are next. This starts by itself.', 'queued questions say where they are in line');
// ── ASK ONCE: places that look the same are one question ────────────────────
const grp = { kind: 'spot_group', group_id: 'many-1', spot_id: 'many-1', question: 'Are all 3 of these G2 doors?', number: 2, of: 4,
  members: [{ group_id: 'g3', spot_id: 'a' }, { group_id: 'g4', spot_id: 'b' }, { group_id: 'g5', spot_id: 'c' }],
  singles: [{ kind: 'spot', group_id: 'g3', spot_id: 'a', number: 2, of: 4 }, { kind: 'spot', group_id: 'g4', spot_id: 'b', number: 2, of: 4 },
    { kind: 'spot', group_id: 'g5', spot_id: 'c', number: 2, of: 4 }] };
const list = [{ kind: 'spot', answer: 'yes', number: 1, of: 4 }, grp, { kind: 'complete_group', answer: null, number: 3, of: 4 }, { kind: 'complete', answer: null, number: 4, of: 4 }];
ok(M.isGroupQuestion(grp) && M.isGroupQuestion(list[2]) && !M.isGroupQuestion(list[0]) && !M.isGroupQuestion(null), 'a group question is told from a single one');
const exp = M.expandGroup(list, 1);
ok(exp.length === 6 && exp[1].group_id === 'g3' && exp[3].group_id === 'g5' && exp[4].kind === 'complete_group', '"No, let me look one by one" puts the places in, one each, in place');
ok(exp.every((x, i) => x.number === i + 1 && x.of === 6), 'the numbers are given again so "Question 3 of 6" stays true');
ok(M.expandGroup(list, 0) === list, 'expanding a single question changes nothing');
ok(M.leftWords(list) === '3 questions left', 'says how many are left, as the one number on the screen');
ok(M.leftWords([{ kind: 'spot', answer: 'yes' }]) === 'No questions left' && M.leftWords([{ kind: 'spot', answer: null }]) === '1 question left', 'one left is singular, none left says so');
// ONE number for the whole flow: tags, floors, heights and walls together; answered yes/no is not shown again and is not counted;
// "not sure" is shown again and stays counted
const flow = [{ kind: 'spot', answer: null }, { kind: 'complete', answer: null }, { kind: 'deck_height', answer: 'yes' }, { kind: 'deck_height', answer: null }, { kind: 'wall_confirm', answer: null }, { kind: 'wall_confirm', answer: 'not_sure' }];
ok(M.leftWords(flow) === '5 questions left', 'heights and walls count with the tags; an answered height is not counted');
ok(M.leftWords(M.withAnswer(flow, 0, 'yes')) === '4 questions left' && M.leftWords(M.withAnswer(flow, 0, 'not_sure')) === '5 questions left', 'an answer takes one off; "not sure" is shown again so the number does not move, and never goes up');
// ROUND 2: one number, and only what is true
ok(!/by itself/.test(M.leftWords(list)) && !/read all/i.test(JSON.stringify(M.doneWords({ summary: { unread_places: 3 } }))), 'the screen never says the app read all the other tags');
ok(M.unreadWords({ unread_places: 4 }) === 'The app could not read 4 tags by itself. The takeoff lists them.' && M.unreadWords({ unread_places: 1 }).includes('1 tag by itself') && M.unreadWords({}) === '' && M.unreadWords(null) === '', 'it says how many tags could not be read, and nothing when none');
ok(M.doneWords({ summary: { unread_places: 2, not_asked: [] } }).extra.includes('could not read 2 tags'), 'the done screen says the same');
ok(M.doneWords({ summary: { unread_places: 0, read_by_app: [{ tag: 'G2', says: 'G2 on the 3rd floor: x.' }] } }).extra === '', 'the done screen text holds nothing per floor');
const rl = M.readByAppLines({ read_by_app: [{ tag: 'G2', noun: 'door', answered: true, says: 'G2 on the 2nd floor: a' }, { tag: 'G2', says: 'G2 on the 3rd floor: b' }, { tag: 'G2', says: 'G2 on the 5th to 7th floor: c' }, { tag: 'S36', says: 'S36 on the 2nd floor: d' }] });
ok(rl.length === 2 && rl[0].line === 'The app now reads the G2 doors by itself. The earlier answers are kept on record.', 'one short line per tag, however many floors');
ok(rl[0].details.length === 3 && rl[0].details[0].includes('2nd') && rl[0].details[2].includes('5th to 7th'), 'the per-floor sentences are kept for More detail, in the server order');
ok(rl[1].tag === 'S36' && rl[1].details.length === 1, 'the same rule for any tag');
ok(M.readByAppLines({}).length === 0, 'nothing read by the app, no line');
const nobody = M.readByAppLines({ read_by_app: [{ tag: 'W4', noun: 'window', answered: false, says: 'x' }] });
ok(nobody.length === 1 && nobody[0].line === 'The app now reads the W4 windows by itself.', 'no word of earlier answers where nobody gave one, and a window is not called a door');
ok(M.tagTapHelp({ tags: 'window' }).startsWith('Tap the picture on every window tag that has no circle.') && M.tagTapHelp({ tags: 'door' }).includes('every door tag that') && M.tagTapHelp({}) === M.TAG_TAP_HELP && M.tagTapHelp(null) === M.TAG_TAP_HELP, 'the tap help asks about the tags the question is about');
const jsxSrc = require('fs').readFileSync(require('path').join(__dirname, '..', '..', 'app', 'projects', '[id]', 'plan-questions.jsx'), 'utf8');
// an answer the drawings point to is not an answer somebody gave: the tick and "your saved answer" are for a saved one only
ok(/\{selected && !offered \? <Check /.test(jsxSrc) && !/\{selected \? <Check /.test(jsxSrc) && /selected && !offered \? `\$\{said\}\. This is your saved answer/.test(jsxSrc)
  && /offered=\{b\.selected && !b\.saved\}/.test(jsxSrc), 'the tick is only on a saved answer');
for (const screen of ['plan-questions.jsx', 'plan-tools.jsx']) {
  // a style written twice in one sheet silently loses the first
  const src = read(`app/projects/[id]/${screen}`);
  const sheets = src.split('StyleSheet.create({').slice(1).map((x) => x.split('\n});')[0]);
  const twice = sheets.flatMap((x) => { const names = [...x.matchAll(/^ {2}(\w+): \{/gm)].map((m) => m[1]); return names.filter((n, k) => names.indexOf(n) !== k); });
  ok(sheets.length > 0 && twice.length === 0, `${screen}: no style is written twice (${twice.join(', ')})`);
}
ok(jsxSrc.includes('<ReadByApp summary={data.summary}') && jsxSrc.split('<ReadByApp summary').length === 3 && jsxSrc.includes('More detail'), 'both screens use the one short line with a More detail tap');
ok(!/read_by_app\) \|\| \[\]\)\.map\(\(r\) => \(/.test(jsxSrc), 'the screen no longer prints a sentence per floor');
const sup = M.dropReadByApp([{ kind: 'spot_group', group_id: 'gA', members: [{ group_id: 'gA' }, { group_id: 'gB' }] }, { kind: 'spot_group', group_id: 'gC', members: [{ group_id: 'gC' }] }, { kind: 'complete', group_id: 'gB' }], { read_by_app: [{ group_id: 'gA' }, { group_id: 'gB' }] });
ok(sup.length === 1 && sup[0].group_id === 'gC', 'a tag the app now reads is never asked (a stale or mixed list cannot ask it)');
{ // the number at the top is what is still to be shown in this visit, and the places somebody opened one by one stay open
  const f0 = [{ group_id: 'a', spot_id: '1', answer: null }, { group_id: 'a', spot_id: '2', answer: 'not_sure' }, { group_id: 'a', spot_id: '3', answer: 'yes' }];
  const k = (...i) => new Set(i.map((n) => M.pictureKey(f0[n])));
  ok(M.openCount(f0) === 2 && M.openCount(f0, k(0)) === 1 && M.openCount(f0, k(0), k(1)) === 0 && M.leftWords(f0, new Set(), k(1)) === '1 question left', 'skipped, or left Not sure in this visit: it is not shown again, so it is not counted');
  for (let m = 0; m < 27; m += 1) {
    const qs3 = [0, 1, 2].map((n) => ({ group_id: 'g', spot_id: String(n), answer: [null, 'not_sure', 'yes'][Math.floor(m / 3 ** n) % 3] }));
    for (let s = 0; s < 8; s += 1) {
      const sk = new Set(), se = new Set(); let steps = 0, at = -1;
      qs3.forEach((q, n) => { if ((s >> n) & 1) (q.answer ? se : sk).add(M.pictureKey(q)); });
      const said = M.openCount(qs3, sk, se);
      while ((at = M.nextOpen(qs3, at + 1, sk, se)) >= 0 && steps < 9) { steps += 1; (qs3[at].answer ? se : sk).add(M.pictureKey(qs3[at])); }
      if (steps !== said) ok(false, `the number says ${said}, ${steps} were shown (${JSON.stringify(qs3)}, ${s})`);
    }
  }
  ok(true, 'the number is how many are shown before the end, in every mix of answers, skips and earlier Not sures');
  const opened = new Set(grp.members.map((m) => `${m.group_id}/${m.spot_id}`));
  ok(M.keepSingles(list, opened).length === 6 && M.keepSingles(list, new Set(['g3/a'])) === list && M.keepSingles(list, new Set()) === list, 'a list read again does not put the places somebody opened back into one question; new places are still asked together');
  const fl = (seen, more) => ({ kind: 'complete', group_id: 'g', spot_id: 'complete', seen, ...more });
  ok(M.pictureKey(fl('~aa')) !== M.pictureKey(fl('~bb')) && M.pictureKey(fl('r1~aa')) === M.pictureKey(fl('r2~aa')) && M.pictureKey(fl('', { members: [{ seen: '~a' }] })) !== M.pictureKey(fl('', { members: [{ seen: '~b' }] })),
    'a floor with other circles is another picture: fetched again and asked again');
}
ok(M.dropReadByApp(list, { read_by_app: [] }) === list, 'nothing read by the app, nothing dropped');
const scrOnce = read('app/projects/[id]/plan-questions.jsx');
ok(/spotAnswerMany\(projectId, q\.members, verdict, q\.shown\)/.test(scrOnce) && /const verdict = size && givenInches\(value\) \? value : q\.verdicts \? q\.verdicts\[mark \? 'yes' : value\] : undefined/.test(scrOnce), 'the screen sends one verdict for a group, taken from the question as the server wrote it');
ok(/isGroupQuestion\(q\) && verdict === 'open_one_by_one'/.test(scrOnce), 'only a button that says open_one_by_one opens the places one at a time, and saves nothing');
ok(/if \(isFloorQuestion\(q\)\) return planToolsAPI\.spotCrop/.test(scrOnce), 'the whole-floor picture is never kept from before an answer');
ok(/loadPic=\{\(m\) => planToolsAPI\.spotCrop\(projectId, m\.group_id, m\.spot_id, q\.kind === 'spot_group'\)/.test(scrOnce) && /\/crop\$\{tight \? '\?tight=true' : ''\}/.test(read('src/utils/api.js')), 'a place in a group is cut close (the tag, the door and its size)');
ok(/const heading = data\.checking \? 'Your next question' : data\.more \? `Question \$\{index \+ 1\}` : unknown \? UNCONFIRMED : changing \? CHANGING\s*: withArchitect\(q\) && !openCount\(questions, visit\.skipped, visit\.seen\) \? WITH_ARCHITECT : leftWords\(questions, visit\.skipped, visit\.seen\)/.test(scrOnce) && !/progressWords\(index/.test(scrOnce) && !/wallProgressWords\(questions\)/.test(scrOnce.replace(/import[\s\S]*?from/, '')) && /unreadWords\(data\.summary\)/.test(scrOnce), 'the heading is one number (how many are left) and the line under it says only what is true');
ok(/const ahead = \(i\) => i >= 0 && i !== index && !isFloorQuestion\(questions\[i\]\)/.test(scrOnce) && (scrOnce.match(/fetchCrop\(questions\[/g) || []).length === 2 && /ahead\(to\) \? fetchCrop\(questions\[to\]\)/.test(scrOnce) && /if \(ahead\(then\) && then !== to\) return fetchCrop\(questions\[then\]\)/.test(scrOnce), 'the whole-floor picture is never fetched ahead of the last answer');
ok(/spot-questions\/answer-many/.test(read('src/utils/api.js')), 'the group answer call is wired');

// a doubtful outline and the floor's "No, one has no circle"
ok(M.markOf(M.markValue('D36')) === 'D36' && M.markOf('yes') === null, 'a mark button carries its mark');
ok(M.answersMany({ kind: 'complete', members: [{}, {}] }) && !M.answersMany({ kind: 'complete' }) && M.answersMany({ kind: 'spot_group' }), 'a floor question of several lists is answered in one call');
ok(/q\.marks\.map\(\(m\)/.test(scrOnce) && /name=\{`It is \$\{m\}`\}/.test(scrOnce), 'a doubtful outline offers each mark of the schedule');
// "It is a tag" is one button; then the marks, never narrower than a finger, however many the schedule has
const sixteen = Array.from({ length: 16 }, (_, i) => `W${i + 1}`);
for (const w of [320, 366, 520, 900]) {
  const c = M.markColumns(sixteen, w), cell = (w - 8 * (c - 1)) / c;
  ok(cell >= M.MARK_MIN_W && c >= 3, `a mark button is wide enough on a ${w} wide row (${Math.round(cell)})`);
}
ok(M.markColumns(['EXT-D12A', 'D1'], 366) < M.markColumns(['D1', 'D2', 'D3', 'D4', 'D5'], 366), 'a long mark gets a wider button');
ok(M.markColumns(['D1'], 366) === 1 && M.markColumns([], 0) === 1, 'one mark, or none');
ok(/answer\(q\.marks \? 'which_mark' : 'yes'\)/.test(scrOnce) && /value === 'which_mark'\) \{ setMarkFor/.test(scrOnce) && /setMarkFor\(''\)/.test(scrOnce), 'the marks come after "It is a tag", save nothing by themselves, and there is a way back');
// what a tap did is said, a tap that changed nothing too
ok(/^Nothing was added\. 1 place you tapped is already counted/.test(M.tappedWords({ added: 0, reopened: 0, already: 1 })), 'a tap on a counted tag is not silent');
ok(/asked again/.test(M.tappedWords({ added: 0, reopened: 1, already: 0 })) && /^Saved 1 place\. Next: which mark is it\?/.test(M.tappedWords({ reopened: 1 })), 'a tap where somebody said "not a tag" says it is asked again');
ok(M.tappedWords({ added: 2 }) === 'Saved 2 places. Next: which mark is each one?', 'two new places');
ok(/tappedWords\(res\)/.test(scrOnce), 'the screen says it');
// a place a person said is not a tag is listed, with Undo
const saidNo = { floor: '2nd floor', person: true, why: 'Maria answered "Not a tag".', counted: false };
ok(M.notCountedButton(saidNo) === 'Undo' && M.notCountedVerdict(saidNo) === 'not_sure' && M.notCountedReason(saidNo) === saidNo.why && M.notCountedTitle([saidNo]) === 'Not counted, and why (1)', 'a mistaken "Not a tag" can be taken back');
const saidYes = { floor: '2nd floor', person: true, mark: 'D36', noun: 'door', why: 'Maria answered "It is a tag: D36" on 3 May.', counted: true };
ok(M.notCountedReason(saidYes) === `Counted. ${saidYes.why}` && M.notCountedButton(saidYes) === 'Undo' && M.notCountedVerdict(saidYes) === 'not_sure' && M.notCountedTitle([saidYes]) === 'Counted by a person (1)', 'a mistaken Yes is shown with who gave it, and can be taken back');
ok(!/every tag/.test(M.NOTHING_TO_ASK.body), 'nothing to ask never claims that everything was read');
// a ring to tap is wide enough for a finger when the picture opens: 36 px on a phone, whatever the sheet and the ring
ok(M.tapZoom(6, 340, 60 / 2300) === 6 && M.tapZoom(6, 340, 26 / 2300) === 12 && M.tapZoom(3, 1000, 26 / 2300) === 4 && M.tapZoom(6, 340, 0) === 6 && M.tapZoom(0, 340, 0.01) === 0,
  'small rings open the picture larger, others as before');
ok([20, 24, 32, 45, 60].every((r) => 340 * M.tapZoom(6, 340, r / 2300) * r / 2300 >= M.RING_PX || M.tapZoom(6, 340, r / 2300) === 12), 'a ring is 36 px wide, or the picture is as large as it gets');
ok((scrOnce.match(/ring=\{image\.ring\}/g) || []).length === 2 && /tapZoom\(start, w, ring\)/.test(read('src/components/TapPicture.jsx')), 'on the phone and on the laptop');
// the count questions that are still being put together: the others are asked meanwhile, and no end is said
const waitList = M.mergeLists(null, { spot: { state: 'none', questions: [], summary: {} }, deck: { questions: [] }, columns: { state: 'none', questions: [], coming: true }, layers: { questions: [] }, walls: { questions: [] } });
ok(waitList.coming === true && !waitList.questions.length && !waitList.lost, 'a list that is still coming says so');
const hereList = M.mergeLists(waitList, { spot: { state: 'none', questions: [], summary: {} }, deck: { questions: [] }, columns: { state: 'ready', questions: [RQ('r1')] }, layers: { questions: [] }, walls: { questions: [] } });
ok(!hereList.coming && hereList.state === 'ready' && hereList.questions.length === 1, 'and once they are here they are asked');
ok(/const looking = \(coming && open < 0\) \|\|/.test(scrOnce) && /\(data\.coming && !coming\)/.test(scrOnce) && /setTimeout\(\(\) => read\(\)/.test(read('src/components/PlanQuestionsBanner.jsx')), 'never "nothing to ask" before that; both screens ask again by themselves');
const partList = M.mergeLists(null, { spot: { state: 'none', questions: [], summary: {} }, deck: { questions: [] }, columns: { state: 'ready', questions: [RQ('r1')], unchecked: 'x' }, layers: { questions: [] }, walls: { questions: [] } });
ok(partList.lost === true && partList.questions.length === 1 && !hereList.unchecked && /columns\.unchecked\) \|\| \(more\.layers && more\.layers\.part_unread\)\) missed = true/.test(read('src/components/PlanQuestionsBanner.jsx')), 'a list that says a part of it could not be checked is shown, and the end is not said');
// a whole floor is marked on a bigger picture; two places as near as two tags stay two
ok((scrOnce.match(/<TapPicture zoom=\{follow\.floor \?/g) || []).length === 2 && /onTap\(tapFraction\(px, py, box\.w, box\.h, ratio\), near\)/.test(read('src/components/TapPicture.jsx')), 'the floor picture opens zoomed in');
ok(M.toggleTap([{ x: 0.5, y: 0.5 }], { x: 0.512, y: 0.5 }, 24 / 2196).length === 2, 'two tags side by side can both be marked when zoomed in');
ok(/if \(q\.tap && value === 'no'\)/.test(scrOnce) && /spotMissing\(projectId, f\.id, f\.taps, f\.seen\)/.test(scrOnce), 'No on the floor question lets the person tap the tag with no circle');
ok(/spot-questions\/missing/.test(read('src/utils/api.js')), 'the tapped places are sent');

// places not counted without a question: named, with a picture and the button that reverses it
const nc = { floor: '2nd floor', mark: 'D1', sheet: 'A-101', noun: 'door', why: "It's a line in a table on the sheet, not a real door.", counted: false };
const ncYes = { ...nc, counted: true };
ok(M.notCountedTitle([nc, nc]) === 'Not counted, and why (2)' && M.notCountedTitle(null) === 'Not counted, and why (0)', 'the list says how many');
ok(M.notCountedTitle([nc, ncYes]) === 'Not counted, and why (1). Counted by a person (1)' && M.notCountedTitle([ncYes]) === 'Counted by a person (1)', 'a place a person counted is not said to be left out');
ok(M.notCountedHead(nc) === '2nd floor, D1' && M.notCountedSheet(nc) === 'Sheet A-101' && M.notCountedReason(nc) === nc.why, 'each is named with its reason, as the server words it');
ok(M.notCountedButton(nc) === 'Count it: this is a real door' && M.notCountedButton({ ...nc, noun: 'window' }) === 'Count it: this is a real window' && M.notCountedVerdict(nc) === 'tag', 'one button counts it');
ok(M.notCountedButton({ ...nc, noun: 'item' }) === 'Count it: this is a real door or window', 'a kind the app cannot name is not guessed');
ok(M.notCountedButton(ncYes) === 'Undo' && M.notCountedVerdict(ncYes) === 'not_sure' && M.notCountedReason(ncYes) === 'Counted. A person said this is a real door.', 'it says it was counted, and Undo leaves no answer behind');
const ncSrc = read('src/components/NotCounted.jsx');
ok(/\{open \? list\.map/.test(ncSrc) && /if \(!open\) return undefined;/.test(ncSrc) && /const \[leftOutOpen, setLeftOutOpen\] = useState\(false\)/.test(scrOnce), 'closed at first, and no picture is fetched before it is opened');
ok(/setFailed\(\{ key: k, words \}\)/.test(ncSrc) && /return failWords\(e\);/.test(scrOnce), 'an answer that was not saved says so on its card');
ok(/<NotCounted rows=\{data\.not_counted\}/.test(scrOnce) && (scrOnce.match(/\{notCounted\}/g) || []).length === 3, 'the list is on the finished screen, the laptop screen and the phone screen');
ok(/spotAnswer\(projectId, r\.group_id, r\.spot_id, notCountedVerdict\(r\), r\.shown, r\.seen\)/.test(scrOnce), 'its button answers through the same call');

// the slab note lists, and "An earlier answer" above its button so No is directly below Yes
const at = (t, from = 0) => screen.indexOf(t, from);
const block = screen.slice(at('const proposalBlock'), at('const deckBlock'));
ok(block.indexOf('An earlier answer') >= 0 && block.indexOf('An earlier answer') < block.indexOf('<PlanButton big variant="primary"') && !/Your earlier answer/.test(screen),
  'the earlier answer is said above its button, never between Yes and No, and never as "yours": it can be another person\'s');
// ── a saved answer reads as saved, with a tick on its button, and is not asked again one floor at a time ──
const asked0 = { kind: 'deck_height', id: 'g', answer: null, where: 'Then the full-height walls are 9\'-8". Nothing is counted until you confirm it.', help: 'Look at the yellow box.',
  finishes: 'Until you answer, no wall square feet are shown for floors 2 and 3.', changed: 'Ann said 9". Please check it again.', earlier_option: 'o2', floor_revs: { a: 0 } };
const saved0 = M.withSaved ? { ...M.withSaved(asked0, { answer: 'yes', saved: { where: 'Saved: 8" slab (Bo, Dec 22, 2026).', help: 'This is saved. To change it, tap another answer.' }, floor_revs: { a: 1 }, provenance: 'height picked by Bo' }), answer: 'yes' } : {};
ok(/^Saved: 8" slab/.test(saved0.where) && !saved0.changed && !saved0.finishes && saved0.earlier_option === null && saved0.floor_revs.a === 1
  && !/Nothing is counted|Until you answer/.test(JSON.stringify([saved0.where, saved0.help, saved0.finishes])), 'after Yes the question says what was saved, not that nothing is counted');
const unsure0 = M.withSaved ? M.withSaved(saved0, { answer: 'not_sure', floor_revs: { a: 2 } }) : {};
ok(unsure0.where === asked0.where && unsure0.finishes === asked0.finishes && /Saved as Not sure/.test(unsure0.changed || '') && !unsure0.provenance, 'after Not sure its own words are back');
ok(/\.\.\.withSaved\(q, res\), answer: value/.test(screen), 'the question as it was asked is what is kept, not the one already marked as answered');
ok(!!M.withSaved && M.withSaved({ kind: 'deck_height', answer: 'yes', where: 'Saved: 8" slab (Bo).', help: 'h', finishes: '' }, { answer: 'not_sure' }).where === '', 'Not sure on a floor that was opened as saved no longer says a thickness is saved');
ok((block.match(/tick\(isPicked\(o\)\)/g) || []).length === 4 && (block.match(/tick\(q\.tapped === 'not_sure'\)/g) || []).length === 2 && /<Check /.test(screen), 'the saved answer has a tick on every kind of button');
const place = /const place = useCallback\(([\s\S]*?)\n  \}, \[/.exec(screen)[1];
ok(/nextOpen\(list, from, visit\.skipped, visit\.seen\)/.test(place) && /else if \(to < 0 && list\.length\) setFinished\(true\)/.test(place) && !/setIndex\(0\)/.test(screen)
  && /if \(to < 0\) await afterLast\(\)/.test(screen) && (screen.match(/await goOn\(/g) || []).length === 4, 'after the last answer: the finished screen, never question 1 again');
ok(/if \(kept >= 0\) \{ setIndex\(kept\); return; \}\s*place\(data, 0\);/.test(screen), 'opening the screen with everything answered says so');
// floors just left "Not sure" never come back as if they were asked again, also when the server asks them together with others
const left = { kind: 'deck_height', floor_keys: ['a', 'b'], answer: 'not_sure' };
ok(M.leftUnsure(left, new Set(['a', 'b', 'c'])) && !M.leftUnsure(left, new Set(['a'])) && !M.leftUnsure({ ...left, answer: null }, new Set(['a', 'b'])) && !M.leftUnsure({ ...left, floor_keys: [] }, new Set())
  && !M.leftUnsure({ kind: 'spot', answer: 'not_sure' }, new Set()), 'only a question whose every floor was left Not sure just now, and is saved so');
ok(/leftUnsure\(x, visit\.unsure\)\) visit\.seen\.set\(pictureKey\(x\), 'not_sure'\)/.test(screen), 'and it is not shown a second time in one visit');
// ── several sheets behind one question: every picture says which floors it is for ──
const sheets2 = { kind: 'deck_height', pictures: [{ sheet: 'S-204', floors: 'the 3rd floor' }, { sheet: 'S-205', floors: 'the 4th floor' }] };
ok(!!M.picCaption && M.picCaption(sheets2) === 'Sheet S-204, the 3rd floor. The other sheet is under the answers.', 'the first picture is named with its floors when it is not for all of them');
const oneSheet = (question, sheet = 'S-204') => M.picCaption({ kind: 'deck_height', question, pictures: [{ sheet, floors: '' }] });
ok(oneSheet('Floors 3 to 8: 8.5" slab, read from A-601. Correct?') === 'Sheet S-204.' && oneSheet('The 3rd floor: how thick is the slab over it?') === 'Sheet S-204.',
  'the picture is named when the question names another sheet, or none');
ok(oneSheet('Floors 3 to 8: 8" slab, read from S-204. Correct?') === '' && oneSheet('The roof: 8" slab, read from S-206.00. Correct?', 'S-206.00') === ''
  && oneSheet('Floors 2 and 3: 8" slab, read from S\u2011203 and S\u2011204. Correct?') === '', 'and not a second time when the question names it');
ok(oneSheet('The 3rd floor: 8" slab, read from S-2045. Correct?') === 'Sheet S-204.' && oneSheet('The 3rd floor: 8" slab, read from S-204.01. Correct?') === 'Sheet S-204.'
  && oneSheet('The 3rd floor: 8" slab, read from FS-204. Correct?') === 'Sheet S-204.', 'a longer sheet number is another sheet');
ok(M.picCaption({ kind: 'spot', pictures: [{ sheet: 'S-204' }] }) === '' && M.picCaption({ kind: 'deck_height', pictures: [] }) === '', 'no picture, no caption');
// ── a tap that was refused is never followed by "All done" ──
const again = [{ kind: 'spot', answer: null }, { kind: 'deck_height', floor_keys: ['a', 'b'], answer: 'yes' }, { kind: 'deck_height', floor_keys: ['c'], answer: null }];
ok(!!M.questionForFloors && M.questionForFloors(again, ['a']) === 1 && M.questionForFloors(again, ['b', 'c']) === 2 && M.questionForFloors(again, ['x']) === -1
  && M.questionForFloors(again, undefined) === -1, 'after a refusal the question about her floors is found: an open one first, else what was saved');
ok(/questionForFloors\(questions, floors\)/.test(screen) && /questionForFloors\(d\.questions, q\.floor_keys\)/.test(screen) && /keepFloors\.current = q\.floor_keys \|\| \[\]/.test(screen)
  && /if \(kept >= 0\) \{ setIndex\(kept\); return; \}/.test(screen), 'and it is shown instead of the finished screen');
ok(/refusedOver = deck && !!q\.answer && !!myNote/.test(screen) && /title="Leave it as it is"/.test(screen) && (screen.match(/\{leaveButton\}/g) || []).length === 2, 'with a way on that keeps the other answer, on a phone and on a laptop');
// ── the tick on "Not sure" is for a person who tapped it: a No is saved as "no answer" too ──
ok(!/tick\(q\.answer === 'not_sure'\)/.test(screen) && unsure0.tapped === 'not_sure' && saved0.tapped === null, '"Not sure" has a tick only where it was tapped');
ok(/See it on sheet \$\{sheetWords\(p\)\}/.test(screen), 'and so are the other pictures\' buttons');
ok(/q\.general_line/.test(screen) && /q\.also_line/.test(screen) && /q\.also_notes/.test(screen) && /q\.general_notes/.test(screen),
  'the screen shows the counted notes, the general ones and the list of notes with no thickness');
// a slab question never falls back to the wall drawing, and a picture opened by a button never drops the question's own
ok(!/deckCrop\(projectId, q\.id, 'wall'/.test(screen), 'no deck question asks for the wall drawing');
const side = screen.slice(screen.indexOf('const showSlab'), screen.indexOf('const header'));
ok(/sideSeq\.current \+= 1/.test(side) && !/[^e]seq\.current/.test(side), 'the pictures a button opens are counted apart from the question picture');
// ONE template for one figure: the same Yes, No, Not sure, in that order; No and Not sure are not the same answer
ok((block.match(/q\.one_figure \? \(\s*<View style=\{styles\.buttons\}/g) || []).length === 1 && block.indexOf('title={q.buttons.no}') > 0
  && block.indexOf('title={q.buttons.no}') < block.indexOf("answer('unsure')") && /title=\{q\.buttons\.no\}[^\n]*answer\('not_sure'\)/.test(block),
  'a one-figure question has Yes, then No, then Not sure, and Not sure turns nothing down');
ok(/phone && \(deck \|\| sizeQ\) \? null : notesBlock/.test(screen) && block.indexOf('phone ? notesBlock : null') > block.indexOf("answer('unsure')"),
  'on a phone the notes of a slab question (a conflict too) sit under its answers');
// A SHORT, WIDE WINDOW: a phone on its side (844x390, 667x375, 568x320) or a zoomed laptop page (720x450, 1093x520). The picture was
// above the answers there: after a Yes the next one came with its buttons in sight and its picture scrolled away.
ok(M.lowWindow && [[844, 390], [667, 375], [568, 320], [720, 450], [1093, 520]].every(([w, h]) => M.lowWindow(w, h)), 'a phone on its side and a zoomed page are low windows');
ok(M.lowWindow && [[390, 844], [320, 568], [320, 260], [430, 400], [768, 1024], [1280, 900], [1366, 657]].every(([w, h]) => !M.lowWindow(w, h)), 'a phone held upright (also with its keyboard up), a tablet and a laptop are not');
ok(/const low = lowWindow\(win\.width, win\.height\);/.test(screen) && /const phone = low \|\| win\.width < PHONE_MAX;/.test(screen), 'the screen asks');
{
  const beside = screen.slice(screen.indexOf('if (low) return'), screen.indexOf('return (', screen.indexOf('if (low) return') + 20));
  const [left, right] = [beside.slice(0, beside.indexOf('styles.lowAsk')), beside.slice(beside.indexOf('styles.lowAsk'))];
  ok(/\{pic\}/.test(left) && !/ScrollView/.test(left) && /ScrollView/.test(right) && /\{answerBar\}/.test(right), 'the picture stands beside the question and its answers, and nothing scrolls it away');
}
// on a phone the zoom button is a magnifier and "Bigger", on one line; the full words are its accessibility label
ok(/accessibilityLabel=\{bigName\}[\s\S]{0,400}<Search [\s\S]{0,200}numberOfLines=\{1\}>Bigger</.test(screen) && !/whereStack/.test(screen),
  'the zoom button on a phone says "Bigger" on one line, in the same place on every question');
// the earlier figure can be kept on a conflict, and Not sure on a floor that had a yes turns nothing down
ok(block.indexOf('options.filter((o) => o.keep)') > 0 && block.indexOf('options.filter((o) => o.keep)') < block.indexOf("answer('unsure')")
  && /answer\(q\.answer === 'yes' \? 'unsure' : 'not_sure'\)/.test(block), 'a conflict offers to keep the earlier figure after Yes');
// several floors can share a question that differs from the structural plan, or one figure: both screens can take them apart
ok((block.match(/\{splitButton\}/g) || []).length === 2 && /deck && q\.split \?/.test(screen) && /choice === 'split'/.test(screen),
  'floors asked together can be taken apart on the one-figure screen and on the ask');
// ── floors with no slab question are never silent ───────────────────────────
const row = { floor: '3rd floor', line: 'The 3rd floor: no structural plan for this floor was found in the set.', question_id: 'x', other: { label: 'Enter the slab thickness' } };
const none = M.mergeDeck({ state: 'done', questions: [], summary: {} }, { questions: [], no_slab: [row] });
ok(M.noSlabRows(none).length === 1 && none.state === 'done' && none.questions.length === 0, 'the floors are listed when nothing is left to ask, and are no open question');
const some = M.mergeDeck({ state: 'none', questions: [], summary: {} }, { questions: [{ kind: 'deck_height', id: 'q', answer: null }], no_slab: [row] });
ok(M.noSlabRows(some).length === 1 && some.questions.length === 1 && M.nextOpen(some.questions, 0) === 0, 'and beside the questions they are not one of them');
ok(M.noSlabRows(M.mergeDeck({ state: 'done', questions: [] }, { questions: [] })).length === 0, 'no floors, no block');
ok(M.NO_SLAB_TITLE === "Wall square feet can't be worked out for these floors", 'the words of the block');
const noSlabScreen = read('app/projects/[id]/plan-questions.jsx');
ok((noSlabScreen.match(/<NoSlabFloors /g) || []).length === 1 && !/noSlabBlock/.test(noSlabScreen), 'shown on the finished screen only, never under a question');
ok(M.allAnswered([{ answer: 'yes' }, { answer: 'not_sure' }]) && !M.allAnswered([{ answer: null }]) && M.allAnswered([]), 'every question has an answer');
const nothing = { state: 'none', questions: [], summary: {} };
const way = M.bannerFor(nothing, { questions: [], no_slab: [row] });
ok(way && way.words === "Wall square feet can't be worked out for 1 floor" && way.button === 'See why' && !way.primary, 'no questions at all: the floors still have a way in');
const asks = M.bannerFor(nothing, { questions: [{ kind: 'deck_height', answer: null }], no_slab: [row] });
ok(asks && asks.words === '1 quick question about wall heights' && asks.primary, 'open wall-height questions have a way in');
// "See why" opens the floor list itself, whatever else is open; a refused save there never leaves "All done" over a question
ok(way.see === 'floors' && !asks.see, 'See why asks for the floor list');
ok(/see=\$\{b\.see\}/.test(read('src/components/PlanQuestionsBanner.jsx')) && /see !== 'floors'/.test(noSlabScreen) && /<NoSlabFloors /.test(noSlabScreen), 'the screen opens it');
ok(/const pending = open >= 0;/.test(noSlabScreen) && /else if \(pending\) \{\s*cards\.push/.test(noSlabScreen) && /if \(!cards\.length && !waiting\) \{[^}]*doneWords\(data\)/.test(noSlabScreen) && !/floorsFirst/.test(noSlabScreen), 'never "All done" over an open question, however the screen got there');
ok(/setFinished\(false\);\s*startedFor\.current = '';\s*setLoadState\('failed'\)/.test(noSlabScreen), 'a list that was not read leaves nothing finished');
ok(/if \(data !== listNow\.current\) return;[^\n]*\n\s*const key = listKey\(data\);/.test(noSlabScreen), 'only the newest list decides where to start: an older one drawn late does not end the visit over a question that just came');
ok(/const d = await load\(\);\s*if \(!d\) return;/.test(noSlabScreen), 'finished only after the list was read again');
ok(/setFailSaid/.test(noSlabScreen), 'the reason the server gave is shown');
ok(/slab_unread/.test(read('src/components/DrawingsDisagree.jsx')), 'the slab part alone says try again');
const was = [{ group_id: 'walls', spot_id: 'w1', answer: null }];
ok(M.newQuestionWords(was, [...was, { group_id: 'deck', spot_id: 'd9', answer: null }]) === 'The drawings changed. There is 1 new question.', 'one new question');
ok(M.newQuestionWords(was, [...was, { group_id: 'deck', spot_id: 'd9', answer: null }, { group_id: 'deck', spot_id: 'd8' }]) === 'The drawings changed. There are 2 new questions.', 'two');
ok(M.newQuestionWords(was, was) === '' && M.newQuestionWords([], null) === '', 'nothing new, nothing said');
ok(/drawings changed|newQuestionWords/.test(noSlabScreen) && /'Answer it'/.test(noSlabScreen), 'with a button to it');
ok(/setUnread/.test(read('src/components/DrawingsDisagree.jsx')), 'a failed comparison is said on Takeoff & Model');
ok(M.bannerFor(nothing, { questions: [], no_slab: [] }) === null && M.bannerFor(null, null) === null, 'nothing, no box');
ok(M.bannerFor({ state: 'ready', summary: { open: 2, banner: '2 quick questions would finish X' } }, null).words === '2 quick questions would finish X', 'the server words come first');

// ── nobody gets stuck: a picture that did not load, an answer that was not taken, "Skip this one" ──────────────────────
{
  const L = (...a) => a.map((answer, i) => ({ group_id: 'g', spot_id: `s${i}`, answer }));
  const sk = (list, ...i) => new Set(i.map((n) => M.pictureKey(list[n])));
  const three = L(null, null, null);
  ok(M.nextOpen(three, 1, sk(three, 0)) === 1 && M.nextOpen(three, 2, sk(three, 1)) === 2 && M.nextOpen(three, 3, sk(three, 2)) === 0, 'a skip goes on to the next open question, round once');
  ok(M.nextOpen(three, 0, sk(three, 0, 1, 2)) === -1, 'every one skipped: the end screen');
  const mix = L('yes', null, 'not_sure', null);
  ok(M.nextOpen(mix, 0, sk(mix, 1)) === 3 && M.nextOpen(mix, 0, sk(mix, 1, 3)) === 2, 'one left Not sure at an earlier visit is asked again, after the open ones');
  const unsure = L('not_sure', 'not_sure');
  ok(M.nextOpen(unsure, 1, new Set(), sk(unsure, 0)) === 1 && M.nextOpen(unsure, 0, new Set(), sk(unsure, 0, 1)) === -1, 'Not sure on every question goes round once, then the end screen');
  ok(M.nextOpen(L('yes', 'no'), 1) === -1, 'every one answered: the end screen, never question 1 again');
  ok(M.skippedOpen(mix, sk(mix, 0, 1)).length === 1, 'an answered question is not a skipped one');
  ok(M.skippedOpen([{ ...three[0], geometry_hash: 'new' }], sk(three, 0)).length === 0, 'its walls changed since it was skipped: it is asked again');
  ok(M.skippedWords(1).title === 'You skipped 1 question.' && /It is still open\. You can answer it now/.test(M.skippedWords(1).body) && M.skippedWords(2).title === 'You skipped 2 questions.' && /They are still open/.test(M.skippedWords(2).body), 'the end screen says how many are open');
  ok([[1, 1], [2, 1], [2, 2], [3, 1], [3, 2], [5, 3]].every(([n, m]) => /does not know yet/.test(M.skippedWords(n, m).body)) && !/still open/.test(M.skippedWords(2, 2).body) && !/stays open/.test(M.skippedLine(true)),
    'an answer with no reply yet is never called open');
  const said = (status) => M.notTakenWords(status ? { response: { status, data: {} } } : { message: 'Network Error' });
  ok([0, 400, 403, 404, 409, 500].every((c) => /not (be )?saved|company admin/i.test(said(c)) && said(c).includes(`"${M.SKIP}"`)), 'an answer that was not taken is said, with the way on that always works');
  ok(/may not be saved.*internet may be off/.test(said(0)) && !/internet/.test(said(404)) && !/internet/.test(said(500)), 'the internet is blamed only when there was no reply');
  ok(!/Not sure/.test(zoomSrc) && !/Not sure/.test(M.pictureFailedWords(false) + M.pictureFailedWords(true)), 'a picture that did not load never tells a person to tap Not sure');
  ok(/title="Try again" onPress=\{onRetry\}/.test(zoomSrc) && /onError=\{onBroken\}/.test(zoomSrc), 'it offers Try again, and a picture that cannot be drawn is one that did not load');
  ok([0, 404, 500].every((c) => M.notTakenBrief(c ? { response: { status: c } } : {}).includes(`"${M.SKIP}"`)) && !M.notTakenBrief({ response: { status: 409 } }), 'the short words have the way on too, and never replace a reason');
  ok(M.NO_PICTURE_HELP.includes('"Try again"') && M.NO_PICTURE_HELP.includes(`"${M.SKIP}"`), 'Help without a picture says what to press');
  // a change that did not arrive: the question still holds the earlier answer
  const w = (id, answer) => ({ kind: 'wall_confirm', group_id: 'walls', spot_id: id, geometry_hash: 'h', answer });
  const sent = (q, o) => new Map([[M.pictureKey(q), o]]);
  ok(M.changesNotSaved([w('a', 'yes')], sent(w('a'), { choice: 'no' })).length === 1, 'Yes is stored, No was sent: the change is missing');
  ok(!M.changesNotSaved([w('a', 'no')], sent(w('a'), { choice: 'no' })).length && !M.changesNotSaved([w('a', null)], sent(w('a'), { choice: 'no' })).length
    && !M.changesNotSaved([w('a', 'yes')], new Map()).length, 'a stored one is not missing, and a question with no answer is simply open');
  const d = (o) => ({ kind: 'deck_height', group_id: 'deck', spot_id: 'd', answer: 'yes', picked_option: 'o1', floor_revs: { f: 1 }, ...o });
  const gave = (choice, more) => sent(d(), { choice, revs: { f: 1 }, ...more });
  ok(M.changesNotSaved([d()], gave('slab:9')).length === 1 && M.changesNotSaved([d()], gave('o2')).length === 1 && !M.changesNotSaved([d()], gave('o1')).length, 'a thickness too, typed or picked');
  ok(!M.changesNotSaved([d({ picked_option: null, floor_revs: { f: 2 } })], gave('slab:9')).length && M.changesNotSaved([d({ floor_revs: { f: 2 } })], gave('slab:9', { refused: true })).length === 1,
    'a typed one is told by the revision of the floors, unless it was refused: then the new revision is somebody else\'s');
  ok(M.changeWords(1).title === 'Your change to 1 question was not saved.' && M.changeWords(2).title === 'Your changes to 2 questions were not saved.' && /may not be saved/.test(M.changeWords(1, true).title), 'and it is said');
  // every list: one that does not come never hides the others
  const sp = { state: 'ready', questions: [{ kind: 'spot', group_id: 'g', spot_id: 's' }], summary: {} }, dk = { questions: [d()], no_slab: [] }, wl = { questions: [w('a')] }, cl = { questions: [CQ('c1')] }, ll = { questions: [LQ('l1')] };
  const every = { spot: sp, deck: dk, columns: cl, layers: ll, walls: wl }, names = Object.keys(M.QUESTION_LISTS);
  const kinds = (x) => x.questions.map((q) => q.kind).join();
  const full = M.mergeLists(null, every);
  ok(names.join() === Object.keys(every).join() && kinds(full) === 'spot,deck_height,column_confirm,layer_confirm,wall_confirm' && !full.lost && !full.unchecked, 'all of them came, in the order they are asked');
  ok(names.every((n) => { const x = M.mergeLists(null, { ...every, [n]: null }); return x.lost && x.questions.length === names.length - 1 && x.state === 'ready'; }), 'one did not come at opening: the others are asked, and it is said');
  ok(names.every((n) => { const x = M.mergeLists(full, { ...every, [n]: null }); return !x.lost && x.unchecked && kinds(x) === kinds(full); }), 'one did not come later: its questions stay, and the end does not say All done');
  // the room questions come in the same reading as the layers: when that part alone could not be read, it is said and nothing disappears
  const rm = { kind: 'room_area', id: 'r1' }, half = { ...every, layers: { questions: [LQ('l1')], part_unread: 'X' } };
  const h0 = M.mergeLists(null, half), h1 = M.mergeLists(M.mergeLists(null, { ...every, layers: { questions: [LQ('l1'), rm] } }), half);
  ok(h0.lost && kinds(h0) === kinds(full) && M.mergeLists(h0, half).lost && !M.mergeLists(h0, every).lost, 'the room questions could not be read at opening: the others are asked, and it is said');
  ok(!h1.lost && h1.unchecked && h1.questions.some((q) => q.id === 'r1') && !M.wasRead(rm, half) && M.wasRead(LQ('l1'), half) && M.wasRead(rm, every), 'or later: they stay, and nothing is taken as read');
  ok(/missingWhy\(got\)/.test(read('app/projects/[id]/plan-questions.jsx')) && M.missingWhy && M.missingWhy(half) === 'X', 'and the end screen gives the reason of the server');
  // the count questions come in the same reading as the columns, and can fail alone too, or not be built yet
  const ct = { kind: 'count_ringed', id: 'n1', group_id: 'n1' }, withCt = { ...every, columns: { questions: [CQ('c1'), ct] } };
  const noCt = { ...every, columns: { questions: [CQ('c1')], unchecked: 'the counts could not be checked just now' } }, ctComing = { ...every, columns: { questions: [CQ('c1')], coming: true } };
  const c0 = M.mergeLists(null, noCt), c1 = M.mergeLists(M.mergeLists(null, withCt), noCt), c2 = M.mergeLists(M.mergeLists(null, withCt), ctComing);
  ok(c0.lost && !c0.unchecked && kinds(c0) === kinds(full) && M.mergeLists(c0, noCt).lost && !M.mergeLists(c0, withCt).lost, 'the counts could not be checked at opening: some questions did not open');
  ok(!c1.lost && c1.unchecked && c1.questions.filter((q) => q.id === 'n1').length === 1 && c1.questions.length === full.questions.length + 1, 'or later: the count questions stay');
  ok(!M.wasRead(ct, noCt) && !M.wasRead(ct, ctComing) && M.wasRead(CQ('c1'), noCt) && M.wasRead(ct, withCt), 'nothing is taken as read');
  ok(c2.coming && !c2.lost && !c2.unchecked && c2.questions.some((q) => q.id === 'n1') && !M.mergeLists(null, ctComing).lost, 'while they are put together again they stay, and it is no fault');
  ok(!M.mergeLists(c1, every).questions.some((q) => q.id === 'n1') && !M.mergeLists(c1, every).unchecked, 'a full reading without it takes it off');
  ok(M.missingWhy(noCt) === noCt.columns.unchecked && M.missingWhy(half) === 'X' && M.missingWhy(every) === '' && /missingWhy\(got\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'the end screen gives the reason of the server for both');
  ok(M.notAllWords(true, noCt.columns.unchecked).body === 'The counts could not be checked just now. Your saved answers are safe.', 'as a sentence');
  const prep = M.mergeLists(null, { ...every, spot: { state: 'preparing', questions: [], progress: { pages_total: 5 } } });
  const still = M.mergeLists(prep, { ...every, spot: null });
  ok(still.state === 'preparing' && still.progress.pages_total === 5, 'a wait goes on through one lost reading');
  const r = (status, data = {}) => ({ response: { status, data } });
  ok(M.openFailWords([r(503, { detail: 'Too large.' }), {}, {}]) === 'Too large.' && /internet/.test(M.openFailWords([{}, r(500)])) && /internet/.test(M.openFailWords([r(0)]) + M.prepareFailWords(r(0))) && !/internet/.test(M.openFailWords([r(500)]) + M.openFailWords([r(429)])), 'why no list opened: the server\'s reason, and the internet only when there was no reply');
  ok(!/answer/.test(M.prepareFailWords({}) + M.prepareFailWords(r(500))), 'getting the questions ready is no answer');
  ok(/question before this one/.test(M.goneWords(r(409))) && /question before this one: X/.test(M.goneWords(r(409, { code: 'refresh', detail: 'X' }))), 'a question that left the list is not taken for the one on the screen');
  // one answer document per place: a refusal names who answered since, and a taken answer moves the revision on
  const since = r(409, { detail: { message: 'Ann answered this question since your screen loaded (no).' } });
  ok(M.failWords(since) === M.answeredSince(since) && /^Ann answered/.test(M.notTakenWords(since)) && /question before this one: Ann/.test(M.goneWords(since)) && !M.answeredSince(r(409, { detail: 'x' })) && !M.answeredSince({}), 'who answered since is said');
  const vs = M.withVersion([w('a'), w('b')], 1, { rev: 3, evidence_hash: 'e3' });
  ok(vs[1].rev === 3 && vs[1].evidence_hash === 'e3' && vs[0].rev === undefined && M.withVersion(vs, 1, {})[1].rev === 3 && M.withVersion(vs, -1, { rev: 9 }).every((x) => x.rev !== 9), 'an answer can be corrected from the screen that gave it');
  ok(M.pictureKey({ ...w('a'), picture_hash: 'p1' }) !== M.pictureKey({ ...w('a'), picture_hash: 'p2' }), 'a wall question that stands for other apartments has another picture');
  const b0 = M.bannerFor(null, null, { layers: ll, columns: cl, walls: { questions: [w('a'), { ...w('b'), answer: 'yes' }] } });
  const beside = M.bannerFor(null, { questions: [], no_slab: [row] }, { columns: cl });
  ok(beside.primary && /about columns$/.test(beside.words) && beside.also.button === 'See why' && beside.also.see === 'floors' && !b0.also, 'the floors with no slab keep their way in beside other questions');
  ok(b0 && b0.primary && /^3 quick questions about walls and columns$/.test(b0.words) && M.bannerFor(null, null, { layers: ll }).words === '1 quick question about walls' && M.bannerFor(null, null, { layers: null, walls: { questions: [] } }) === null, 'column, layer and wall questions have a way in of their own');
  ok(!/other answers/.test(M.goneDone(1, false).body) && /other answers are saved/.test(M.goneDone(1, true).body) && !/All done/.test(M.goneDone(1, true).title), 'the end does not call that done');
  ok(/tap "Skip"/i.test(M.placesFailWords(r(500))) && !/Try again/.test(M.placesFailWords(r(409))) && /may not be/.test(M.placesFailWords({})), 'the places after a No');
  const code = screen.replace(/\/\/.*$/gm, '');
  const skipFn = /const skip = useCallback\(([\s\S]*?)\n  \}, \[/.exec(code)[1];
  ok(!/planToolsAPI|await|load\(|if \(saving/.test(skipFn), 'Skip this one sends nothing and waits for nothing');
  const skips = [...code.matchAll(/<(AnswerButton|PlanButton)[^>]*(text|title)=\{SKIP\}[^>]*>/g)].map((m) => m[0]);
  ok(skips.length === 4 && /text=\{follow\.floor \? SKIP : 'Skip'\}/.test(code) && skips.every((b) => !/disabled|busy/.test(b)), 'it is on every question, phone and laptop, and is never greyed out');
  ok(!/id === q\.id\)/.test(code.slice(code.indexOf('const load = '), code.indexOf('const skip = '))) && /note\.id === nameOf\(q\)/.test(code) && /inOrder\(queue, nameOf\(q\)/.test(code) && /inOrder\(queue, f\.name/.test(code), 'a question is found again by the name every kind has: a tag question has no id, a wall question\'s is the one for its link');
  ok(/if \(!q \|\| tooSoon\(\)\) return;/.test(skipFn) && (code.match(/\|\| !settled\} onPress=\{\(\) => answer\(/g) || []).length === 6 && /looked && \(group \? groupSeen === pictureKey\(q\) : image\.state/.test(code), 'the second of two quick taps answers nothing and skips nothing');
  ok(['yes', 'no'].every((v) => new RegExp(`savingKey === '${v}'\\}\\s*disabled=\\{hold \\|\\| \\(opens\\('${v}'\\) \\? !settled : blind\\)\\} onPress=\\{\\(\\) => answer\\(${v === 'yes' ? "q\\.marks \\? 'which_mark' : " : ''}'${v}'\\)`).test(code))
    && /disabled=\{saving \|\| blind\} onPress=\{\(\) => answer\(markValue\(m\)\)\}/.test(code), 'Yes, No and a mark need their picture on the screen');
  ok(/const opens = \(v\) => group && !!q\.verdicts && q\.verdicts\[v\] === 'open_one_by_one';/.test(code), 'only the button that saves nothing does not wait for the pictures of a group');
  const picks = [...code.matchAll(/onPress=\{\(\) => answer\((o\.id|sameAs\.option_id)[^\n]*/g)].map((m) => code.slice(code.lastIndexOf('<PlanButton', m.index), m.index));
  ok(picks.length === 6 && picks.every((b) => /blind/.test(b)), 'so does every thickness');
  ok(/encodeURIComponent\(key\)\}\/\$\{n\}\/crop/.test(api) && !/(questions|disagreements)\/\$\{(?!encodeURIComponent)/.test(api), 'every id is written into its link safely');
}

// two answers to one question: the second leaves when the first has come back, also when that one failed
(async () => {
  const queue = new Map(); const log = []; const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const call = (name, ms, bad) => () => { log.push(`${name} sent`); return wait(ms).then(() => { log.push(`${name} back`); if (bad) throw new Error(name); return name; }); };
  const slowYes = M.inOrder(queue, 'walls/w1', call('yes', 40, true)).catch(() => 'lost');
  const no = M.inOrder(queue, 'walls/w1', call('no', 1));
  const other = M.inOrder(queue, 'walls/w2', call('other', 1));
  ok((await Promise.all([slowYes, no, other])).join() === 'lost,no,other', 'each call gets its own reply');
  ok(log.indexOf('no sent') > log.indexOf('yes back') && log.indexOf('other sent') < log.indexOf('yes back'), 'a corrected answer never overtakes the slow one before it; another question does not wait');
  await wait(0);
  ok(queue.size === 0, 'nothing is kept');
const typeQ = { kind: 'wall_confirm', unit: 'wall_type', answer: null, prefill: 'P2', choices: [{ value: 'P2', text: 'Type P2' }] };
ok(M.wallSend('type:P2').answer === 'yes' && M.wallSend('type:P2').choice === 'P2', 'a type button is a yes with the type');
ok(M.wallSend('no').answer === 'no' && M.wallSend('no').choice === null, 'the other buttons carry no type');
ok(M.typeButtons(typeQ)[0].selected && M.typeButtons(typeQ)[0].value === 'type:P2', 'the only type comes highlighted and still needs the tap');
ok(M.typeButtons({ kind: 'wall_confirm' }).length === 0, 'an apartment question has no type buttons');
ok(/P2/.test(M.typeAnswerNote({ ...typeQ, answer: 'yes', choice: 'P2' })), 'what was picked is said');
ok(!M.wallNoAsksWhere(typeQ) && !M.wallNoAsksWhere({ kind: 'wall_confirm', unit: 'floors' }) && M.wallNoAsksWhere({ kind: 'wall_confirm', unit: 'apartment' }),
  'where a wall is missing is asked only after a No that says so');
ok(M.holdsAnswer({ ...typeQ, answer: 'yes', choice: 'P2' }, { choice: 'type:P2' }) && !M.holdsAnswer({ ...typeQ, answer: 'yes', choice: 'P2' }, { choice: 'type:P9' }),
  'a picked type the server holds is not said to be lost');
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
})();
