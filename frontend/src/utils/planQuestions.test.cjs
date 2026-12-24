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
ok(M.nextToAnswer(qs, 0) === 1 && M.nextToAnswer(qs, 2) === 3 && M.nextToAnswer(qs, 4) === 1, 'the next open question, going round once');
ok(M.nextToAnswer([{ answer: 'yes' }, { answer: 'not_sure' }], 0) === 1, 'when only "not sure" is left it is asked again');
ok(M.nextToAnswer([{ answer: 'yes' }, { answer: 'no' }], 0) === -1 && M.nextToAnswer([], 0) === -1, 'nothing left: -1');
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

// ── wired ───────────────────────────────────────────────────────────────────
const tools = read('app/projects/[id]/plan-tools.jsx');
ok((tools.match(/^import PlanQuestionsBanner /gm) || []).length === 1 && (tools.match(/<PlanQuestionsBanner/g) || []).length === 1, 'Takeoff & Model mounts the banner once (one import, one use)');
ok(/hero\.kind === 'ready' \? <PlanQuestionsBanner projectId=\{projectId\} allowed=\{allowed\}( onShown=\{setAskingQuestions\})? \/>/.test(tools), 'only after the drawings are read, and only for who may use plan tools');
const api = read('src/utils/api.js');
ok(['spotQuestions', 'spotPrepare', 'spotCrop', 'spotAnswer'].every((n) => api.includes(`${n}: async`)), 'the four calls exist');
ok(/spot-questions\/\$\{groupId\}\/\$\{spotId\}\/answer`, \{ answer \}/.test(api), 'an answer is sent as { answer }');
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
ok(M.isFloorQuestion(L[2]) && !M.isFloorQuestion(L[0]), 'the last question of a group is the whole-floor one');
ok(M.zoomWidth(375, 2) === 750 && M.nextZoom(1, 1) === 1.5 && M.nextZoom(4, 1) === 4 && M.nextZoom(1, -1) === 1, 'zoom steps stop at both ends');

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
ok(/\$\{q\.evidence \|\| ''\}/.test(read('app/projects/[id]/plan-questions.jsx')) && /\$\{q\.id\}:\$\{q\.evidence\}/.test(read('app/projects/[id]/plan-questions.jsx')),
  'a picture is kept for the evidence it was fetched with');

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
ok(/No: these walls are not counted/.test(M.WALL_ANSWER_NOTES.no) && /not confirmed/.test(M.WALL_ANSWER_NOTES.not_sure), 'No and Not sure say what they leave behind');
ok(/wallAnswer\(projectId, q\.id, value, q\.geometry_hash\)/.test(scr) && /wall-questions/.test(read('src/utils/api.js')) && /wallCrop\(projectId, q\.id\)/.test(scr),
  'the screen answers a wall question against the geometry its picture showed, through its own endpoint');

// a wall question: the picture is on the first screen (a new question scrolls to the top; on a laptop the picture
// sits beside the question; on a phone it is held to half the screen height so the question's first line shows).
ok(/scrollRef\.current\.scrollTo\(\{ y: 0/.test(screen) && /\[q && q\.id\]/.test(screen), 'a new question starts at the top of the page');
ok(/const side = wall && isDesktop/.test(screen) && /sideBySide/.test(screen), 'a wall question on a laptop shows the picture beside the question');
ok(/maxHeight=\{picHeight\}/.test(screen) && /maxHeight \? \{ maxHeight \}/.test(zoomSrc), 'the picture is held to a share of the screen height');
ok(/onPress=\{\(\) => ready && setOpen\(true\)\}/.test(zoomSrc), 'tapping the picture makes it bigger (with Bigger / Smaller buttons and sliding)');
// ── "Tap where a wall is missing": optional, after a No, counts nothing ──
ok(M.TAP_TITLE === 'Tap where a wall is missing' && /optional/.test(M.TAP_HELP) && /does not change any count/.test(M.TAP_HELP), 'the follow-up says it is optional and changes no count');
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
ok(/wallAnswer\(projectId, f\.id, 'no', f\.hash, f\.taps\)/.test(screen) && /finishFollow\(false\)/.test(screen) && /title="Skip"/.test(screen),
  'the screen saves the No first, then offers the taps with a Skip');
ok(/if \(isWallQuestion\(q\) && value === 'no'\)/.test(screen), 'only a No on a wall question goes to the follow-up');
ok(/MARKER = 48/.test(read('src/components/TapPicture.jsx')), 'the markers are big (48pt)');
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
const after = screen.slice(screen.indexOf('const wrapUp'), screen.indexOf('const answer = useCallback'));
ok(/if \(allAnswered\(list\)[^\n]*setFinished\(true\)/.test(after) && /nextToAnswer\(list, 0\)/.test(after) && !/setIndex\(0\)/.test(screen)
  && /allAnswered\(next\) \? -1 : nextToAnswer/.test(screen) && (screen.match(/await wrapUp\(/g) || []).length === 2, 'after the last answer: the finished screen, never question 1 again');
ok(/if \(i < 0 \|\| /.test(screen), 'opening the screen with everything answered says so');
// ── several sheets behind one question: every picture says which floors it is for ──
const sheets2 = { kind: 'deck_height', pictures: [{ sheet: 'S-204', floors: 'the 3rd floor' }, { sheet: 'S-205', floors: 'the 4th floor' }] };
ok(!!M.picCaption && M.picCaption(sheets2) === 'Sheet S-204, the 3rd floor. The other sheet is under the answers.', 'the first picture is named with its floors when it is not for all of them');
const oneSheet = (question, sheet = 'S-204') => M.picCaption({ kind: 'deck_height', question, pictures: [{ sheet, floors: '' }] });
ok(oneSheet('Floors 3 to 8: 8.5" slab, read from A-601. Correct?') === 'Sheet S-204.' && oneSheet('The 3rd floor: how thick is the slab?') === 'Sheet S-204.',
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
ok(/questionForFloors\(questions, keepFloors\.current\)/.test(screen) && /keepFloors\.current = q\.floor_keys \|\| \[\]/.test(screen)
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
ok(/phone && deck \? null : notesBlock/.test(screen) && block.indexOf('phone ? notesBlock : null') > block.indexOf("answer('unsure')"),
  'on a phone the notes of a slab question (a conflict too) sit under its answers');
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
ok(M.noSlabRows(some).length === 1 && some.questions.length === 1 && M.nextToAnswer(some.questions, 0) === 0, 'and beside the questions they are not one of them');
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
ok(/see=\$\{box\.see\}/.test(read('src/components/PlanQuestionsBanner.jsx')) && /see !== 'floors'/.test(noSlabScreen) && /\{pending \?/.test(noSlabScreen), 'the screen opens it');
ok(/const pending = open >= 0;/.test(noSlabScreen) && !/floorsFirst/.test(noSlabScreen), 'never "All done" over an open question, however the screen got there');
ok(/setFinished\(false\);\s*startedFor\.current = '';\s*setLoadState\('failed'\)/.test(noSlabScreen), 'a list that was not read leaves nothing finished');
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
console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
