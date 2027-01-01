// Run: node src/utils/sleeveDrawing.test.cjs
// "Sleeve drawing" on Takeoff & Model: the card's words, the floor that opens first, the hole size, the answers, the files, and that the screen is wired.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const S = loadEsm('src/utils/sleeveDrawing.js');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');
const FIX = JSON.parse(read('scripts/fixtures/sleeve_drawing.json'));

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}
const NOW = new Date('2026-12-24T12:00:00Z');
const card = (data, load = 'ok', running = false) => S.sleeveCard({ load, data, running, now: NOW });

ok(card(null, 'loading').badge === 'Checking...' && !card(null, 'loading').canOpen, 'loading: says so and does not open');
ok(!card({ status: 'not_ready' }).canOpen && /after the drawings are read/.test(card({ status: 'not_ready' }).badge), 'before a reading: says what is needed');
ok(card({ status: 'not_ready' }, 'ok', true).tone === 'wait', 'while reading: being made now');
ok(card({ status: 'not_asked', can: true, own: [] }).canOpen && card({ status: 'not_asked', can: true, own: [] }).badge === 'Made when you ask for it', 'nobody asked: nothing is made, and the page has the button');
ok(/already has a sleeve drawing/.test(card({ status: 'not_asked', can: true, own: [{ name: 'S.pdf', floors: ['2'] }] }).badge), 'a job with its own sleeve sheets is told so');
ok(S.ownSheets({ own: [{ name: 'S.pdf', floors: ['2', '3', 'ROOF'] }, { name: 'T.pdf', floors: ['4'] }, { name: '' }] }).join(' | ') === 'S.pdf: floors 2, 3 and roof | T.pdf: floor 4' && S.ownSheets(null).length === 0, 'its files, with the floors each one is of');
ok(card({ status: 'failed' }).tone === 'stop' && !card({ status: 'failed' }).canOpen, 'a failed step is said');
ok(card(FIX.no_rule.list).tone === 'warn' && /Pick the hole size/.test(card(FIX.no_rule.list).badge), 'no rule yet: the card asks for the hole size');
ok(/^Draft of \d floors? for the engineer$/.test(card(FIX.ready.list).badge) && /an engineer must decide/.test(card(FIX.ready.list).note), 'with a rule: a draft for the engineer, and how much he must decide');
ok(card({ status: 'ready', floors: [{ key: '1', drawn: false }], rule: {} }).tone === 'warn', 'no floor drawn: opens and warns, never "ready"');

ok(S.firstFloor([{ key: 'cellar', drawn: true, dimensions: false }, { key: '1', drawn: false }, { key: '2', drawn: true, dimensions: true }]) === '2', 'the first floor with a measured drawing opens');
ok(S.firstFloor([{ key: '1', drawn: false }]) === '1' && S.firstFloor([]) === null, 'none drawn: the first floor; no floors: none');
const FLS = [{ key: '1', drawn: true, dimensions: true, checked: true, placed: 6, not_placed: 45 }, { key: '3', drawn: true, dimensions: true, checked: true, placed: 95, not_placed: 3 }, { key: '4', drawn: true, dimensions: true, checked: false, placed: 97, not_placed: 0 }];
ok(S.firstFloor(FLS) === '3', 'the drawing opens on a floor that was checked and has most of its pipes placed, not on the weakest one');
ok(typeof S.noFloorSheets === 'function' && /P-109/.test(S.noFloorSheets({ sheets_not_used: ['P-109, PLUMBING PENTHOUSE PLAN: its title names no floor that could be read', 'P-110: no title was read for this sheet'] })) && !S.noFloorSheets({}), 'a plan that was not used is named');
ok(S.noFloorSheets({ sheets_not_used: ['P-110: no title was read for this sheet'] }) === 'Not used: P-110: no title was read for this sheet.', 'with its own reason, and no other');
ok(S.noFloorSheets({ sheets_without_a_floor: ['P-109, PLUMBING PENTHOUSE PLAN'] }) === 'Not used: P-109, PLUMBING PENTHOUSE PLAN. Its title names no floor that could be read.' && S.noFloorSheets({ sheets_not_used: ['P-1: x'], sheets_without_a_floor: ['P-1: x'] }) === 'Not used: P-1: x.' && !S.noFloorSheets({ sheets_not_used: [], sheets_without_a_floor: [] }), 'a server of before, and one that sends both names, are read the same');
const LESS = 'Missing: plumbing (no plumbing plan was found).';
ok(S.floorLine({ drawn: true, placed: 0, ducts: { placed: 1 }, lacks: LESS }).startsWith(`${LESS} No sleeve, `) && S.floorLine({ drawn: false, lacks: LESS }) === `${LESS} No plan could be drawn.`, 'what a floor does not have is the first thing its line says');
ok(S.floorOptions([{ key: '2', label: '2nd floor', drawn: true, placed: 1, lacks: LESS }])[0].hint.startsWith(`2nd floor. ${LESS}`) && !/Missing/.test(S.floorLine({ drawn: true, placed: 1, lacks: null })), 'so does the button of the floor; a whole floor says nothing of it');
ok(/\(doc\.lacks \|\| \[\]\)\.map/.test(read('src/components/SleeveDrawing.jsx')) && /\(data\.lacks \|\| \[\]\)\.map/.test(read('src/components/SleeveDrawing.jsx')) && read('src/components/SleeveDrawing.jsx').indexOf('(doc.lacks || [])') < read('src/components/SleeveDrawing.jsx').indexOf('{drawn ? ('), 'all of it stands over the plan, and what no floor has is said once');
ok(S.floorOptions([{ key: 'cellar', label: 'cellar', drawn: true, placed: 1, decide: 0, not_placed: 2 }])[0].hint === 'Cellar. 1 sleeve, 2 not placed.', 'a floor says its counts');
ok(!/nothing for the engineer/.test(S.floorLine({ drawn: true, placed: 1, decide: 0, checked: false })) && /not checked against columns and walls/.test(S.floorLine({ drawn: true, placed: 1, decide: 0, checked: false })), 'a floor that was not checked never says all clear');
const BATH = FIX.ready.floors['2'];
ok(BATH.outlets.length === 3 && BATH.outlets.every((o) => /^F-\d+$/.test(o.no)) && !BATH.sleeves.some((s) => /^F-/.test(String(s.no))), 'toilets and tubs are on a list of their own, not among the pipes');
ok(/^\d+ sleeves?, 3 without a size, 3 fixture outlets, 1 fixture with no place for the outlet/.test(S.floorLine(FIX.ready.list.floors.find((f) => f.key === '2'))), 'the floor line counts them apart');
ok(BATH.outlets.some((o) => /12 in rough-in/.test(S.outletLine(o))) && /size to confirm/.test(S.outletLine(BATH.outlets[0])) && /plumber confirms/.test(S.OUTLETS_LINE), 'an outlet says how its place is known, and that the plumber confirms');
ok(/doc\.outlets_not_placed\.map/.test(read('src/components/SleeveDrawing.jsx')) && /doc\.outlet_notes\.map/.test(read('src/components/SleeveDrawing.jsx')), 'the screen lists what has no place and the notes');
ok(/2 to confirm/.test(S.floorLine({ drawn: true, placed: 5, decide: 0, confirm: 2 })), 'a floor says how many sleeves are not sure');
ok(/^97 sleeves, 95 without a size, 90 not known which pipe/.test(S.floorLine({ drawn: true, placed: 97, no_size: 95, no_service: 90 })) && !/without a size|which pipe/.test(S.floorLine({ drawn: true, placed: 5 })), 'the count of a floor never stands without what is missing from it');
ok(/^Pipes, 3 fixture outlets, and 3 holes for ducts and sprinkler risers\./.test(card(FIX.ready.list).note), 'the card names the outlets and the ducts beside the pipes');
ok(S.wantedSet({ sets: [{ track: 'filed' }] }, 'post_co') === null && S.wantedSet({ sets: [{ track: 'filed' }] }, 'filed') === 'filed', 'a set the drawing does not have is never asked for');

ok(S.inchWords(2) === '2 inches' && S.inchWords(1) === '1 inch' && S.inchWords(1.5) === '1 1/2 inches' && S.inchWords(0.5) === '1/2 inch' && S.inchWords(0) === '', 'inches in words');
const ch = S.ruleChoices({ suggested_add_in: 2 });
ok(ch.filter((c) => c.suggested).length === 1 && ch.find((c) => c.suggested).add_in === 2 && /not the engineer/.test(ch.find((c) => c.suggested).hint), 'one choice is the app\'s suggestion, and is called the app\'s');
const NOTE = { suggested_add_in: 2, source: 'user_choice', add_in: 3, project_note: { sheet: 'P-001', quote: 'SLEEVES 1" LARGER', text: 'hole = the pipe size + 1"' } };
ok(S.ruleChoices(NOTE)[0].add_in === null && /drawings say/.test(S.ruleChoices(NOTE)[0].label) && S.ruleChoices({}).every((c) => c.add_in !== null), 'the way back to the drawings\' own rule is a choice when there is one');
ok(/P-001/.test(S.ruleWhy(NOTE)) && !/No note/.test(S.ruleWhy(NOTE)) && /No note that could be read/.test(S.ruleWhy({})) && /TWICE/.test(S.ruleWhy({ notes: [{ sheet: 'S-001', quote: 'TWICE' }] })), 'why we ask: what the drawings say, or that no note could be read');
ok(S.ruleIs(NOTE, 3) && !S.ruleIs(NOTE, null) && S.ruleIs({ source: 'project_note', add_in: 1 }, null) && !S.ruleIs({ source: 'project_note', add_in: 1 }, 1), 'the choice in use is marked');
ok(S.ruleLine({ source: 'none' }) === '' && /Picked by Pat Smith/.test(S.ruleLine(FIX.ready.list.rule)) && /next standard hole/.test(S.ruleLine(FIX.ready.list.rule)), 'the rule says who picked it and that it goes up to a standard hole');
ok(S.ruleLine({ source: 'project_note', words: 'Hole = pipe size + 1"' }) === 'Hole size: pipe size + 1"', 'the drawings\' own rule is said once');
ok(!/app's suggestion/.test(S.ruleLine({ source: 'user_choice', add_in: 3, suggested_add_in: 2 })), 'another size is not called the app\'s');

const c3 = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];
ok(S.endsAnswer(c3, new Set(['b'])).join() === 'b' && S.endsAnswer(c3, new Set(['a', 'b', 'c'])) === 'all' && S.endsAnswer(c3, new Set()) === 'none', 'picked numbers become ids, all or none');
ok(S.answeredLine({ text: 'Which?', value: ['a', 'b'], of: 5, by: 'Pat' }) === 'Which? 2 of 5 picked, said Pat.', 'an answer is shown with who gave it');
const DROPS = [{ id: 'a', n: 1 }, { id: 'b', n: 2 }, { id: 'c', n: 3 }];
const PAGED = { choices: DROPS, pages: [{ sheet: 'P-102', floor: '2nd floor', name: 'P-1', n: [1, 2] }, { sheet: 'P-104', floor: '4th floor', name: null, n: [3] }] };
ok(S.questionPages(PAGED).map((p) => `${p.sheet}:${p.choices.map((c) => c.id).join('+')}`).join('|') === 'P-102:a+b|P-104:c' && S.questionPages({ pages: [{ sheet: 'A', n: [] }] })[0].choices.length === 0 && !S.shownOnPlan({ choices: DROPS }) && S.shownOnPlan(PAGED), 'a question has a page for each piece of the plan, with the choices that are on it');
ok(S.pageWords(PAGED.pages[0], 0, 2) === '1 of 2. Riser P-1, 2nd floor, P-102' && S.pageWords(PAGED.pages[1], 0, 1) === '4th floor, P-104', 'under a picture stands which riser, floor and sheet it is');
ok(S.dropsThrough(DROPS, new Set(['c', 'a'])).join() === 'a,c', 'those that go through are sent, never the word all: a whole set that goes through is said pipe by pipe');
ok(S.answeredLine({ id: 'drops', text: 'Do they end at the fixtures?', value: ['a'], of: 12, by: 'Pat' }) === 'Do they end at the fixtures? Not all: 1 of 12 goes through, said Pat.' && /^Do they end\? Yes, said Pat/.test(S.answeredLine({ id: 'drops', text: 'Do they end?', value: 'yes', by: 'Pat' })), 'the answer about the drops says how many go through');
ok(/3 drops without a hole/.test(S.floorLine({ drawn: true, placed: 5, drops: 3 })) && !/drop/.test(S.floorLine({ drawn: true, placed: 5 })) && /No hole: called a drop, so check\. \(\?\)$/.test(S.dropLine({ note: 'CW DROP', sheet: 'P-102', why: 'called a drop, so check', check: true })), 'a drop is counted beside the sleeves, and one to be checked is marked');
ok(/q\.kind === 'drops'/.test(read('src/components/SleeveDrawing.jsx')) && /view=\{q\.kind\} line=\{q\.id\}/.test(read('src/components/SleeveDrawing.jsx')) && /doc\.drops\.map/.test(read('src/components/SleeveDrawing.jsx')), 'the screen asks the one question with its pictures and lists the drops');
ok(S.comparisonLine({ same: 16, moved: 51, missing: 179, extra: 28, wrong_size: 0 }) === "16 sleeves are in the same place, 51 moved, 179 only on the job's sheet, 28 only on this draft.", 'the comparison in one line');
ok(/7 at a place where we could not tell/.test(S.comparisonLine({ same: 1, place_only: 7, moved: 0, missing: 0, extra: 0 })), 'a match by place alone is not called the same');
ok(/53/.test(S.comparisonLine({ same: 0, moved: 0, missing: 200, extra: 16, not_compared: 53 })) && /24/.test(S.comparisonLine({ same: 0, moved: 0, missing: 0, extra: 0, other_trades: 24 })), 'what could not be compared, and the holes of other trades, are said');
ok(!/last sheet of the PDF|Nothing in the way/.test(read('src/components/SleeveDrawing.jsx')) && /doc\.checked\.framing/.test(read('src/components/SleeveDrawing.jsx')), 'the screen gives no all-clear of its own and sends nobody to the PDF for the comparison');

ok(S.filePath('2', 'sheet.pdf', 'filed') === 'sleeve-drawings/2/sheet.pdf?set=filed' && S.filePath(null, 'sheet.pdf') === 'sleeve-drawings/all/sheets.pdf' && S.filePath(null, 'schedule.xlsx') === 'sleeve-drawings/all/schedule.xlsx', 'the files\' addresses');
ok(S.fileNameOf('sleeve-drawings/2/drawing.dxf?set=filed', '2026-12-24') === 'Levelog_sleeves_DRAFT_floor_2_2026-12-24.dxf' && S.fileNameOf('sleeve-drawings/all/sheets.pdf', 'd') === 'Levelog_sleeves_DRAFT_all_floors_d.pdf', 'DRAFT is in every file name');
ok(S.saveErrorText({ response: { status: 409, data: { detail: 'Somebody else just changed this.' } } }) === 'Somebody else just changed this.' && S.saveErrorText({ response: { status: 500 } }) === 'It was not saved. Try again.', 'a refused save says why');
ok([{ code: 'ERR_NETWORK', message: 'Network Error', request: {} }, { code: 'ECONNABORTED', message: 'timeout of 120000ms exceeded', request: {} }, { message: 'Network Error', request: {}, response: { status: 0 } }].every((e) => S.saveErrorText(e) === S.NO_ANSWER) && /do not know if it was saved/.test(S.NO_ANSWER) && !/offline|not saved\./i.test(S.NO_ANSWER), 'a save without an answer is not said to have failed');

// the holes of ducts and sprinkler risers: a list and a count of their own
const D = { placed: 24, not_placed: 1 };
ok(S.ductNote([{ placed: 5 }]) === 'Plumbing only: no ducts, no sprinkler.' && S.ductNote([]) === S.ductNote(null), 'a reading without them still says plumbing only');
ok(S.ductNote([{ ducts: D }, { ducts: { placed: 1 } }, {}]) === 'Pipes, and 25 holes for ducts and sprinkler risers.' && /No hole for a duct/.test(S.ductNote([{ ducts: { placed: 0 } }])), 'the card names them apart, and says when none could be placed');
ok(S.ductLine(D) === '24 duct and riser holes, 1 duct or riser not placed' && S.ductLine({ placed: 0, not_placed: 0 }) === '' && S.ductLine(null) === '', 'their count in words');
ok(S.floorLine({ drawn: true, placed: 7, ducts: D }) === '7 sleeves, 24 duct and riser holes, 1 duct or riser not placed.' && S.floorLine({ drawn: true, placed: 7 }) === '7 sleeves.' && /^No sleeve, 24 duct/.test(S.floorLine({ drawn: true, placed: 0, ducts: D })), 'the floor counts the sleeves as before, and the ducts beside them');
ok(S.ductLine({ placed: 5, no_size: 2, no_hole: 3 }) === '5 duct and riser holes, 2 of them with no duct or pipe size on the plans, 3 with the size known and the size of the hole not yet', 'a duct whose own size is printed is not counted as one without a size');
ok(/s\.beside \?/.test(read('src/components/SleeveDrawing.jsx')) && /doc\.comparison\.older/.test(read('src/components/SleeveDrawing.jsx')), 'the job\'s own sleeve sheet stands on each line, and whether it is older than the plans');
ok(/doc\.ducts \? <Ducts/.test(read('src/components/SleeveDrawing.jsx')), 'the screen shows their list');

const own = [S.DRAFT_LINE, S.RULE_TITLE, S.ruleWhy({}), card(FIX.ready.list).badge, S.ruleLine(FIX.ready.list.rule), read('src/components/SleeveDrawing.jsx').replace(/\/\/.*$/gm, '')].join(' ');
ok(!/\bapproved\b|\bfinal\b|for construction/i.test(own), 'never "approved", "final" or "for construction"');
const screen = read('app/projects/[id]/plan-tools.jsx');
ok(/title="Sleeve drawing"/.test(screen) && /<SleeveDrawing /.test(screen) && /reloadSleeves\(\{ after \}\);/.test(screen), 'Takeoff & Model has the card and fetches it again after a reading');
const api = read('src/utils/api.js');
for (const m of ['sleeves:', 'sleeveFloor:', 'sleevePicture:', 'sleeveRule:', 'sleeveAnswer:']) ok(api.includes(m), `api has ${m}`);

// ── the pipes of a riser that stand too near one another ──
const SPR = (o, rule) => ({ rule: rule || {}, spread: { on: false, gap_in: 2, risers: 19, floors: 6, sleeves: 48, left: 8, ...o } });
const box = (d) => (S.spreadBox ? S.spreadBox(d) : { title: '', text: '', button: '' });
ok(S.spreadBox && box({}) === null && box(SPR({ risers: 0 })) === null && box(SPR({}, { needed: true })) === null, 'nothing too close, or no hole size picked yet: no box about it');
ok(box(SPR({})).button === 'Show a suggested spread' && box(SPR({})).on === false && /2 inches between the holes, at 11 of them/.test(box(SPR({})).text) && /not what the plans say/.test(box(SPR({})).text), 'off: the button, the gap, how many it can move, and that it is not what the plans say');
ok(box(SPR({ on: true })).title === 'SUGGESTED, NOT ON THE PLANS' && /48 sleeves are moved/.test(box(SPR({ on: true })).text) && /8 risers are left as the plans draw them/.test(box(SPR({ on: true })).text) && /engineer still decides/.test(box(SPR({ on: true })).text) && /^Go back/.test(box(SPR({ on: true })).button), 'on: the mark, how many moved, how many did not fit, and the way back');
ok(box(SPR({ sleeves: 0, left: 19 })).button === '' && /cannot show them moved apart yet/.test(box(SPR({ sleeves: 0, left: 19 })).text), 'when none can be moved there is no button that does nothing');
ok(/spreadBox\(data\)/.test(read('src/components/SleeveDrawing.jsx')) && /sleeveSpread\(projectId, on, set\)/.test(read('src/components/SleeveDrawing.jsx')) && /suggested, not on the plans/.test(read('src/components/SleeveDrawing.jsx')) && /sleeve-drawings\/spread/.test(read('src/utils/api.js')), 'the screen has the box, saves for the set that is open, and the list says which places are suggested');

const none = (helps) => box(SPR({ sleeves: 0, left: 19, helps })).text;
ok(/The answers to these questions can give the missing sizes/.test(none([{ id: 'riser_corner', floor: '2nd floor' }, { id: 'row_pattern', floor: '2nd floor' }])) && /the size in the corner between a riser and its branch \(asked on the 2nd floor\); whether the pipes of the other risers stand the same way \(asked on the 2nd floor\)\.$/.test(none([{ id: 'riser_corner', floor: '2nd floor' }, { id: 'row_pattern', floor: '2nd floor' }])), 'when none can be moved the line names the questions whose answers can change that, and where they are asked');
ok(/The answer to this question can/.test(none([{ id: 'riser_corner' }])) && !/question/.test(none([])) && !/question/.test(none([{ id: 'something_new' }])), 'one question, none, or one the app has no words for');

// ── two taps within a second ──
const SRC = read('src/components/SleeveDrawing.jsx');
ok(!/view="(ends|yes_no)"[^/]*rev=\{rev\}/.test(SRC) && (SRC.match(/view="(ends|yes_no)"[^/]*rev=\{one\.rev\}/g) || []).length === 2, 'the picture of a question is asked for with the questions it belongs to, never right after an answer');
ok(/q\.picture === 'riser' \? <FloorPicture[^>]*view="riser"[^>]*rev=\{one\.rev\}/.test(SRC), 'a question about a size on a riser diagram has the picture of that place, fetched with the question');
ok(/const asks = .*stillAsked\(/.test(SRC), 'a question that was answered is not asked again while its answer is saved');
const wait = (ms) => new Promise((r) => { setTimeout(r, ms); });
const until = async (f) => { for (let k = 0; k < 600 && !f(); k++) await wait(5); };
(async () => {
  const Q = [{ id: 'a', shown: '1' }, { id: 'b', shown: '2' }];
  if (typeof S.saveLine !== 'function') ok(false, 'saves stand in one line');
  else {
    let now = 0; let most = 0; const said = []; let busy = []; let fetched = 0;
    const line = S.saveLine({ onBusy: (b) => { busy = b; }, onDone: async () => { fetched += 1; } });
    const call = (k, fails) => async () => { now += 1; most = Math.max(most, now); await wait(5); now -= 1; said.push(k); if (fails) throw fails; };
    line.save('a', call('a')); line.save('a', call('a again')); line.save('b', call('b'));
    ok(busy.join() === 'a,b', 'both questions say that they are being saved');
    await until(() => fetched === 1 && !busy.length);
    ok(most === 1 && said.join() === 'a,b', 'one save at a time, the second tap on the same one is the same answer');
    ok(fetched === 1 && busy.length === 0, 'the floor is asked for once, after the last of them');
    const wrong = [];
    line.save('a', call('a', { response: { status: 409 } }), (e) => wrong.push(e)); await until(() => fetched === 2);
    ok(wrong.length === 1 && fetched === 2, 'a real change by somebody else is said, and what is there now is fetched');
    line.save('a', call('a', { response: { status: 500 } }), (e) => wrong.push(e)); await until(() => wrong.length === 2 && !busy.length);
    ok(wrong.length === 2 && fetched === 2, 'one that was not saved fetches nothing');
  }
  if (typeof S.stillAsked === 'function') ok(S.stillAsked(Q, { a: '1' }).map((q) => q.id).join() === 'b' && S.stillAsked(Q, { a: '0' }).length === 2, 'an answered question goes at once; about other places it is asked again');
  else ok(false, 'an answered question goes at once');
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
