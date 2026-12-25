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
ok(/spot-questions\/\$\{groupId\}\/\$\{spotId\}\/answer`, \{ answer, seen: seen || '' \}/.test(api), 'an answer is sent as { answer, seen }');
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
ok(/response\.status === 409\) \{[\s\S]{0,420}setFollow\(null\)[\s\S]{0,420}await load\(\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'the tap step is closed and the list read again when the floor changed under it');
ok(/!isFloorQuestion\(q\) && questions\.some\(isFloorQuestion\)\) \{[\s\S]{0,420}await load\(\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'an answer that moves a circle on a floor reads the list again before that floor is looked at');
{ // the list read again can be the very same list: the screen goes on to the next open question, not back to the one just answered
  const s = read('app/projects/[id]/plan-questions.jsx');
  const at = s.indexOf('!isFloorQuestion(q) && questions.some(isFloorQuestion)) {');
  const branch = s.slice(at, s.indexOf('let next = withAnswer', at));
  ok(at > 0 && /const list = dropReadByApp\(/.test(branch) && /setIndex\(Math\.max\(0, nextToAnswer\(list, 0\)\)\)/.test(branch), 'after an answer that reads the list again the next open question is shown');
  const same = [{ spot_id: 'a', answer: 'yes' }, { spot_id: 'b', answer: null }, { spot_id: 'c', answer: null }];
  ok(M.nextToAnswer(same, 0) === 1, 'the question after the one just answered');
}
const apiSrcSeen = read('src/utils/api.js');
ok(/seen: seen \|\| ''/.test(apiSrcSeen) && /seen: m\.seen \|\| ''/.test(apiSrcSeen), 'both answer calls send the version of the question the screen showed');
ok(/spotAnswer\(projectId, q\.group_id, q\.spot_id, verdict, q\.shown, q\.seen, mark\)/.test(read('app/projects/[id]/plan-questions.jsx')), 'the screen sends what the button says, the question it showed and the version it saw');
ok(M.isFloorQuestion(L[2]) && !M.isFloorQuestion(L[0]), 'the last question of a group is the whole-floor one');
ok(M.zoomWidth(375, 2) === 750 && M.nextZoom(1, 1) === 1.5 && M.nextZoom(8, 1) === 8 && M.nextZoom(1, -1) === 1, 'zoom steps stop at both ends');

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
ok(jsxSrc.includes('<ReadByApp summary={data.summary}') && jsxSrc.split('<ReadByApp summary').length === 3 && jsxSrc.includes('More detail'), 'both screens use the one short line with a More detail tap');
ok(!/read_by_app\) \|\| \[\]\)\.map\(\(r\) => \(/.test(jsxSrc), 'the screen no longer prints a sentence per floor');
const sup = M.dropReadByApp([{ kind: 'spot_group', group_id: 'gA', members: [{ group_id: 'gA' }, { group_id: 'gB' }] }, { kind: 'spot_group', group_id: 'gC', members: [{ group_id: 'gC' }] }, { kind: 'complete', group_id: 'gB' }], { read_by_app: [{ group_id: 'gA' }, { group_id: 'gB' }] });
ok(sup.length === 1 && sup[0].group_id === 'gC', 'a tag the app now reads is never asked (a stale or mixed list cannot ask it)');
ok(M.dropReadByApp(list, { read_by_app: [] }) === list, 'nothing read by the app, nothing dropped');
const scrOnce = read('app/projects/[id]/plan-questions.jsx');
ok(/spotAnswerMany\(projectId, q\.members, verdict, q\.shown\)/.test(scrOnce) && /const verdict = q\.verdicts \? q\.verdicts\[mark \? 'yes' : value\] : undefined/.test(scrOnce), 'the screen sends one verdict for a group, taken from the question as the server wrote it');
ok(/isGroupQuestion\(q\) && verdict === 'open_one_by_one'/.test(scrOnce), 'only a button that says open_one_by_one opens the places one at a time, and saves nothing');
ok(/if \(isFloorQuestion\(q\)\) return planToolsAPI\.spotCrop/.test(scrOnce), 'the whole-floor picture is never kept from before an answer');
ok(/loadPic=\{\(m\) => planToolsAPI\.spotCrop\(projectId, m\.group_id, m\.spot_id, q\.kind === 'spot_group'\)/.test(scrOnce) && /\/crop\$\{tight \? '\?tight=true' : ''\}/.test(read('src/utils/api.js')), 'a place in a group is cut close (the tag, the door and its size)');
ok(/const heading = leftWords\(questions\)/.test(scrOnce) && !/progressWords\(index/.test(scrOnce) && !/wallProgressWords\(questions\)/.test(scrOnce.replace(/import[\s\S]*?from/, '')) && /unreadWords\(data\.summary\)/.test(scrOnce), 'the heading is one number (how many are left) and the line under it says only what is true');
ok(/!isFloorQuestion\(questions\[to\]\)/.test(scrOnce), 'the whole-floor picture is never fetched ahead of the last answer');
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

// the slab note lists, and "Your earlier answer" above its button so No is directly below Yes
const at = (t, from = 0) => screen.indexOf(t, from);
const block = screen.slice(at('const proposalBlock'), at('const deckBlock'));
ok(block.indexOf('Your earlier answer') >= 0 && block.indexOf('Your earlier answer') < block.indexOf('<PlanButton big variant="primary"'),
  'the earlier answer is said above its button, never between Yes and No');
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
