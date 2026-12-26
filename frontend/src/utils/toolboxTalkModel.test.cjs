/**
 * toolbox_talk, ported onto the shared stepper.
 *
 * TWO THINGS THIS FILE EXISTS FOR.
 *
 * 1. THE PAYLOAD KEYS SURVIVE. Both PDF renderers and the kiosk read this log
 *    by key. A renamed key does not crash anything — it silently blanks a
 *    section on a filed §3301.12.3 record. The keys are checked against the
 *    RENDERER'S OWN reads, pulled out of server.py, not a copy typed here.
 *
 * 2. THE #130 RECONCILE SURVIVED THE REWRITE. It is the piece most at risk in
 *    a port, and it is what stops a man who never checked in staying on a
 *    signed attendance sheet — the production case on project
 *    6a5f63bc147407d3261df2c7, where six men were listed on a day five
 *    checked in and the sixth had been refused at the gate.
 *
 * Run:  node src/utils/toolboxTalkModel.test.cjs
 */
const fs = require('fs');
const path = require('path');

const UTILS = __dirname;
const FRONTEND = path.join(UTILS, '..', '..');
const SERVER = fs.readFileSync(
  path.join(FRONTEND, '..', 'backend', 'server.py'), 'utf8');
const SCREEN = fs.readFileSync(
  path.join(FRONTEND, 'app', 'logbooks', 'toolbox_talk.jsx'), 'utf8');

let passed = 0; let failed = 0;
function ok(cond, label) {
  if (cond) { passed += 1; console.log(`  PASS  ${label}`); }
  else { failed += 1; console.log(`  FAIL  ${label}`); }
}

// Load the real modules under bare node.
function load(rel, extra = '') {
  const src = fs.readFileSync(path.join(UTILS, rel), 'utf8')
    .replace(/^import .*$/gm, '')
    .replace(/^export default [\s\S]*$/m, '')
    .replace(/^export (async function|function|const) /gm, '$1 ');
  const names = [...src.matchAll(/^(?:const|function)\s+([A-Za-z_$][\w$]*)/gm)].map((m) => m[1]);
  // eslint-disable-next-line no-new-func
  return new Function(`${extra}\n${src}\nreturn { ${[...new Set(names)].join(', ')} };`)();
}
const RR = load('rosterReconcile.js');
const M = load('toolboxTalkModel.js',
  `const withGateSnapshot = ${RR.withGateSnapshot.toString()};
   const reconcileRoster = ${RR.reconcileRoster.toString()};
   const rowKey = ${RR.rowKey.toString()};
   const isCpEdited = ${RR.isCpEdited.toString()};`);

// ── 1. THE PAYLOAD ──────────────────────────────────────────────────────────
console.log('\n-- the keys the renderer reads --');

// THE FILED DOCUMENT'S BRANCH. This read the combined report's embedded
// copy, which is gone: the report indexes the filed documents and prints
// none. The payload has to carry every key the renderer that PRINTS it
// opens, and that is this one.
// THERE IS NO TOOLBOX BRANCH TO SLICE, AND THIS SLICE IS RETIRED RATHER
// THAN RE-ANCHORED A FOURTH TIME.
//
// Its history is the argument. It read the combined report's embedded copy
// until the report stopped embedding; then the filed document's `elif` arm;
// then the arm spelled `if`, because toolbox became the chain's first when
// the daily jobsite branch went; then it had to dodge
// `if log_type == "preshift_signin"` appearing ABOVE the dispatch, where the
// caller resolves what a synchronous renderer cannot await. Four re-anchors,
// each correct, each one change from being wrong again.
//
// The toolbox sheet is a DECLARATION now and the keys it reads are the list
// itself. `rendererKeys()` asks whichever renderer prints the type, so the six
// conversions still to come do not touch this file.
const RK = require('./rendererKeys.cjs');
// THE PAYLOAD'S OWN TOP LEVEL. `rendererKeys` answers the wider question --
// what the sheet reads off the whole record, project block included -- and
// handed that list, ten assertions demanded a toolbox payload carry `address`
// and `bbl`. `draftBody` fills `data`, so `data` is what is checked.
const topLevel = RK.dataKeys('toolbox_talk');
ok(topLevel.length > 0,
  `${RK.rendererOf('toolbox_talk')} reads no keys at all for a toolbox talk`);
const body = M.draftBody({
  location: 'Gate', companyName: 'AAZ', typeOfWork: 'Concrete',
  meetingTime: '07:30 AM', performedBy: 'Carl CP',
  checkedTopics: { hard_hats: true }, attendees: [],
});
for (const k of topLevel) {
  ok(Object.prototype.hasOwnProperty.call(body, k),
    `payload carries "${k}" — the renderer reads it`);
}
ok(Object.keys(body).length === 7, `the payload is exactly 7 keys (${Object.keys(body).join(', ')})`);

// THE ROSTER'S COLUMNS, FROM THE DECLARATION. This scanned the branch for
// `a.get("x")` with a lookbehind so `td_data.get(` did not match as `a.get(` --
// it did, once. The branch is gone; the columns are the declaration's own
// triples, and `rowKeys` returns them in the order the sheet prints them.
const attKeys = RK.rowKeys('toolbox_talk', 'data.attendees');
ok(attKeys.length > 0,
  `${RK.rendererOf('toolbox_talk')} names no attendance columns at all`);
const row = M.buildAttendees([{
  worker_id: 'w1', worker_name: 'Segundo Pilamunga', company: 'AAZ',
  trade: 'Concrete / Cement', check_in_time: '2026-08-14T11:12:00Z',
  toolbox_talk_confirmed: true, toolbox_talk_confirmed_at: '2026-08-14T11:12:00Z',
}])[0];
for (const k of attKeys) {
  ok(Object.prototype.hasOwnProperty.call(row, k),
    `attendee row carries "${k}" — the renderer reads it`);
}
ok(row.title === 'Concrete / Cement', 'the trade reaches the Title column');
ok(row.gate_confirmed === true, 'and the gate confirmation reaches Confirmed');
ok(row.signature === null,
  'signature stays NULL — a worker does not sign a toolbox talk');
ok(row.signed === false, 'and Present starts unticked; it is the CP\'s mark');

// ── 2. THE #130 RECONCILE ───────────────────────────────────────────────────
console.log('\n-- the reconcile survived the port --');

const FRESH = [{ worker_id: 'w1', worker_name: 'Wilmer Carrillo', company: 'AAZ' }];
const stale = M.buildAttendees([
  { worker_id: 'w1', worker_name: 'Wilmer Carrillo', company: 'AAZ' },
  { worker_id: 'w9', worker_name: 'Segundo Pilamunga', company: 'AAZ' },
]);

let out = M.reconcileAttendees(stale, FRESH);
ok(out.length === 1 && !out.some((a) => a.name === 'Segundo Pilamunga'),
  'DROP: an untouched auto row with no check-in today is gone');

const handAdded = [{ ...M.EMPTY_ATTENDEE(), name: 'Segundo Pilamunga' }];
ok(M.reconcileAttendees(handAdded, FRESH).some((a) => a.name === 'Segundo Pilamunga'),
  'KEEP: a hand-added attendee survives — the CP said he was there');

const edited = stale.map((a) => (a.worker_id === 'w9' ? { ...a, signed: true } : a));
ok(M.reconcileAttendees(edited, FRESH).some((a) => a.name === 'Segundo Pilamunga'),
  'KEEP: an auto row the CP ticked present survives — the tick proves it is his');

ok(M.reconcileAttendees([], FRESH).length === 1,
  'ADD: a man who checked in and was not listed is added');

ok(M.reconcileAttendees(stale, null).length === 2,
  'OFFLINE: a failed fetch keeps everyone — never drop a man because the server was unreachable');

// A blocked worker is not an attendee.
ok(M.buildAttendees([{ worker_id: 'b', worker_name: 'Turned Away', blocked: true }]).length === 0,
  'a worker refused at the gate never reaches an ATTENDANCE roster');
ok(M.buildAttendees([{ worker_id: 'c', worker_name: 'Alert Row', source: 'cert_block' }]).length === 0,
  'and neither does a cert_block alert row');

// ── 3. THE SCREEN IS WIRED TO IT ────────────────────────────────────────────
console.log('\n-- both load paths re-check, as in #130 --');

ok((SCREEN.match(/reconcileAttendees\(/g) || []).length === 2,
  'reconcileAttendees is called on BOTH load paths, not just the server one');
const draftBlock = SCREEN.slice(0, SCREEN.indexOf('setLoading(false);'));
ok(draftBlock.includes('getCheckinsForDate(projectId, date, { marks: false })'),
  'the DRAFT path fetches today\'s check-ins before returning — that early return was the defect');
ok(!SCREEN.includes('setAttendees(d.attendees);'),
  'the stored payload is never trusted unchecked');

// ── THE CASE THAT WAS NEVER TESTED ──────────────────────────────────────────
//
// DEVICE ROUND 4, findings 6/17/3, all one mechanism. The draft path only
// re-checked when the stored roster was NON-EMPTY:
//
//     if (draft.data.attendees.length > 0) { ...fetch and reconcile... }
//     // no else — and the function returns here
//
// so an EMPTY stored roster returned without fetching anything at all. And an
// empty stored roster is trivial to create: draftBody always writes
// `attendees: []` and the autosave fires 800ms after load, so merely OPENING
// this form before anyone tapped in wrote a permanent empty roster for that
// project and date. Production: 13 men checked in, step 3 listed nobody, four
// were added by hand — which is why their In and Title columns printed blank.
//
// The `length > 0` guard came in with #130. It was mine, and this is the case
// it never considered: nothing stored is exactly when the roster must BUILD.
ok(draftBlock.includes('buildAttendees('),
  'the DRAFT path can BUILD, not only reconcile — an empty stored roster rebuilds');
ok(draftBlock.includes('storedRoster.length > 0')
  && draftBlock.indexOf('getCheckinsForDate') < draftBlock.indexOf('storedRoster.length > 0'),
  'and it fetches BEFORE deciding which of the two to do');
// The fetch must not be inside the non-empty branch again.
ok(!/attendees\.length > 0\) \{[\s\S]{0,200}getCheckinsForDate/.test(draftBlock),
  'the fetch is no longer conditional on there being something stored');

// Executed, not grepped: build-from-empty is the behaviour, not the wiring.
ok(M.buildAttendees(FRESH).length === FRESH.length && M.buildAttendees(FRESH).length > 0,
  'buildAttendees turns the day check-ins into a roster');
ok(M.buildAttendees([]).length === 0 && M.buildAttendees(null).length === 0,
  'and an absent check-in list builds nothing rather than throwing');
// OFFLINE STILL KEEPS EVERYONE. The rebuild must not become a new way to lose
// men: `fresh` null means the fetch failed, and the screen passes [] to
// buildAttendees only when there was nothing stored to lose in the first place.
ok(draftBlock.includes('Array.isArray(fresh) ? fresh : []'),
  'offline builds an empty roster only when the stored one was already empty');
ok(M.reconcileAttendees([{ name: 'Kept', worker_id: 'k1' }], null).length === 1,
  'a stored roster is still never dropped when the fetch fails');

// ── 3b. THE WEEKLY GAP — ruling C ───────────────────────────────────────────
console.log('\n-- the weekly gap --');

// A toolbox talk is a WEEKLY obligation and the roster is built from TODAY's
// check-ins, so the men who worked Monday-Wednesday and not today were counted
// against the CP on the home screen and never offered to him on the form.
// Production: 26 worked the week, 13 were on site the day.
const MISSING = [
  { worker_id: 'm1', worker_name: 'Andre Duval', company: 'AAZ' },
  { worker_id: 'm2', worker_name: 'Luis Alvarez', company: 'Vanguard' },
];
ok(M.weeklyGapWorkers(MISSING, []).length === 2,
  'with nobody on the sheet, everyone in the gap is offered');
ok(M.weeklyGapWorkers(MISSING, [{ worker_id: 'm1', name: 'Andre Duval' }]).length === 1,
  'a man already on the roster is NOT offered again');
ok(M.weeklyGapWorkers(MISSING, [{ worker_id: null, name: '  andre   DUVAL ' }]).length === 1,
  'matched by normalised NAME too — the two lists come from different queries');
ok(M.weeklyGapWorkers([...MISSING, MISSING[0]], []).length === 2,
  'and the gap list itself is deduped');
ok(M.weeklyGapWorkers(null, null).length === 0, 'null in, empty out');
ok(M.weeklyGapWorkers([{ worker_id: null, worker_name: '' }], []).length === 0,
  'a row with neither an id nor a name is not a man');

// THE PAYLOAD MUST TELL THE TWO CLAIMS APART. The gate saying a man was on site
// and the CP saying a man attended are different assertions, and a signed sheet
// that renders them identically is the stronger one borrowing the weaker one's
// authority.
const gapRow = M.weeklyGapAttendee(MISSING[0]);
ok(gapRow.added_from === M.ATTENDEE_SOURCES.WEEKLY_GAP,
  'a weekly-gap row is marked as the CP assertion it is');
ok(M.buildAttendees(FRESH)[0].added_from === M.ATTENDEE_SOURCES.GATE,
  'a row built from today check-ins is marked as the gate');
ok(M.EMPTY_ATTENDEE().added_from === M.ATTENDEE_SOURCES.MANUAL,
  'and a hand-typed row is marked as neither');
ok(gapRow.time === '' && gapRow.gate_confirmed === false,
  'a weekly-gap row claims NO check-in time and no gate confirmation — it has none');
ok(gapRow.signed === false,
  'and starts UNTICKED: adding a man to the list is not marking him present');
ok(gapRow.gate_snapshot === undefined,
  'no gate snapshot either — the gate never supplied this row');
ok(M.ATTENDEE_KEYS.includes('added_from'),
  'added_from is part of the asserted payload, so it cannot be dropped silently');

// ── 3c. STEP 1 IS THE ONE GATED STEP ────────────────────────────────────────
console.log('\n-- step 1 --');
const FULL = {
  location: 'Gate', companyName: 'AAZ', typeOfWork: 'Demo',
  meetingTime: '07:30 AM', performedBy: 'CP',
};
ok(M.missingStepOneFields(FULL).length === 0, 'a complete step 1 is complete');
ok(M.STEP_ONE_FIELDS.length === 5, 'all five fields are gated');
for (const k of M.STEP_ONE_FIELDS) {
  ok(M.missingStepOneFields({ ...FULL, [k]: '' })[0] === k,
    `${k} empty is reported BY NAME, so the control can mark itself`);
}
ok(M.missingStepOneFields({ ...FULL, location: '   ' }).includes('location'),
  'whitespace is not a value');
ok(M.missingStepOneFields({}).length === 5 && M.missingStepOneFields(null).length === 5,
  'an absent form is entirely incomplete rather than throwing');

// The screen must mark AND gate from the same list, or the button and the
// fields disagree about what is missing.
ok(SCREEN.includes('const missingStep1 = missingStepOneFields({'),
  'the screen derives the missing list once');
ok(SCREEN.includes('nextDisabled={step === 1 && missingStep1.length > 0}'),
  'Next is gated on step 1 from that list');
ok(SCREEN.includes('missing && s.inputRequired') || SCREEN.includes('missing && <Text style={s.requiredText}>'),
  'and each empty control marks itself rather than one blanket error');
// GATED ONLY ON STEP 1. Steps 2-4 must page freely — everywhere else in this
// app an incomplete step marks and never gates.
ok(!/nextDisabled=\{(?!step === 1)/.test(SCREEN),
  'no other step is gated');

// ── 3d. AUTOFILL ────────────────────────────────────────────────────────────
console.log('\n-- autofill --');
ok(/if \(!existing\?\.data\?\.location\) \{/.test(SCREEN),
  'location autofills only when the record does not already carry one');
ok(/if \(!existing\?\.data\?\.performed_by\) \{/.test(SCREEN),
  'and so does performed_by — a filed value always wins');
ok(/projectData\?\.address \|\| projectData\?\.location \|\| projectData\?\.name/.test(SCREEN),
  'location comes from the project the CP is standing on');
ok(/user\?\.full_name \|\| user\?\.name/.test(SCREEN),
  'performed_by comes from the man holding the phone');

// ── 3e. THE RECORD CAN TELL THE TWO CLAIMS APART ────────────────────────────
console.log('\n-- added_from is RENDERED, not just stored --');

// Storing the provenance and printing every row identically defeats the reason
// for storing it: the gate saying a man was on site and the CP saying a man
// attended are different assertions, and a signed sheet that renders them the
// same way is the stronger one lending its authority to the weaker.
// ONE MAP, AND IT IS THE FORMATTER NOW.
//
// The helper existed so two renderers of the same roster could not drift
// apart, and the reason it still matters is that the drift it prevents is
// between the SHEET and the LABEL: "added by the CP" and "walked through the
// gate" are different claims about the same man, and a signed record that
// renders them identically is the stronger one lending its authority to the
// weaker.
//
// `_attendee_source_label` was the branch's; the branch is deleted and
// `attendee_source` in lib/legal_render/formatters.py is the same closed
// three-value map. THE CLAIM IS THAT THERE IS EXACTLY ONE -- a second copy is
// how the two renderers drifted in the first place.
{
  const fmt = RK.PRIMITIVES; // formatters live beside the primitives
  const defs = (RK.SERVER.match(/def _attendee_source_label\(/g) || []).length
    + (RK.FORMATTERS.match(/\ndef attendee_source\(/g) || []).length;
  ok(defs === 1,
    `the provenance label has ${defs} definitions; one renderer, one map`);
  ok(fmt.length > 0, 'the primitives file was not read');
  // AND THE DECLARATION NAMES IT, so the column really goes through the map
  // rather than printing the stored token -- `weekly_gap` under a heading
  // reading "Added by" on a filed attendance record.
  const cols = RK.declFields('toolbox_talk')
    .filter((f) => f.path === 'added_from');
  ok(cols.length === 1 && cols[0].formatter === 'attendee_source',
    `the Added by column is bound to ${JSON.stringify(cols)}`);
  ok(cols[0].label === 'Added by',
    `the column is headed ${JSON.stringify(cols[0].label)}`);
}
// NARROWED. This meant "the toolbox placeholders are not left one column short
// of their header" and was written as a global ban on colspan 6 — which the
// PRE-SHIFT sheet then legitimately needed when it gained a signature column
// (B10). Scoped to the two toolbox tables, which is what it was always about.
// Same over-broad shape as four earlier assertions on this project.
// Same anchors, same reason as the slice above.
// SAME ANCHORS, SAME REASON as the slice above: the end is the next branch
// arm, found rather than named, so neither a new conversion nor a deletion
// moves it.
// THE RAGGED TABLE CANNOT OCCUR ANY MORE, which is a stronger outcome than
// the assertion that used to guard against it.
//
// The claim was that the empty-state placeholder spans its own header: a
// placeholder narrower than the header renders a ragged table on the one
// document nobody re-renders. It was pinned at colspan="7", narrowed to a
// measured comparison when two columns were correctly dropped, and now the
// engine draws no placeholder row at all -- a roster with no rows to show is
// the declared sentence under the section heading, with no header above it.
// There are no two widths to disagree.
//
// SO THE CLAIM BECOMES: the roster says in words that it is empty, and the
// declaration names a sentence for it to say.
{
  const decl = RK.declaration('toolbox_talk');
  const at = decl.indexOf('"path": "data.attendees"');
  ok(at > 0, 'the toolbox declaration has no attendance table');
  const none = /"none_text": "([^"]+)"/.exec(decl.slice(at));
  ok(!!none, 'the attendance table declares no empty state, so a talk with '
    + 'no roster prints a numbered heading over nothing');
  ok(/"empty": "none_documented"/.test(decl.slice(at, at + 400)),
    'the attendance table omits itself when empty instead of saying so');
}
// The three labels must be distinguishable, and an OLD record must not be
// given one it never earned.
// THE THREE WORDS, WHERE THE MAP NOW LIVES. They were in the toolbox branch
// and are `_ATTENDEE_SOURCES` in lib/legal_render/formatters.py -- the same
// closed set, read by the `attendee_source` formatter the declaration names.
for (const [k, v] of [['gate', 'Gate'], ['weekly_gap', 'CP &mdash; this week'],
  ['manual', 'CP &mdash; added']]) {
  ok(RK.FORMATTERS.includes(`"${k}": "${v}"`), `${k} renders as "${v}"`);
}
// AND THE SET IS CLOSED. Every attendee filed before `added_from` existed came
// from the gate or from the CP's own typing with no way to tell which, and a
// fourth provenance is exactly as unknown as an absent one. Both read as an
// em-dash: we do not know, and the record says so.
ok(/_ATTENDEE_SOURCES\.get\(_s\(v\)\.lower\(\), "&mdash;"\)/
  .test(RK.FORMATTERS),
  'a row filed BEFORE the field existed reads as unknown, never as a guess');

// The in-app viewer carries it too, compressed the way it already compresses
// gate-confirm — at phone width the table cannot take a sixth column.
const SITE = fs.readFileSync(
  path.join(__dirname, '..', '..', 'app', 'site', 'logbooks.jsx'), 'utf8');
ok(/const cpAdded = \(a\) =>/.test(SITE), 'the viewer has the predicate');
ok(/added_from === 'weekly_gap' \|\| a\.added_from === 'manual'/.test(SITE),
  'and marks only the two CP-asserted provenances');
ok(/cpAdded\(a\) \? ' ‡' : ''/.test(SITE), 'the mark rides on the name');
ok(/attendees\.some\(cpAdded\) && \(/.test(SITE),
  'with a legend shown only when there is something to explain');

// ── 3f. THE NEXT GATE IS LABELLED AS THE EXCEPTION ──────────────────────────
const CHROME = fs.readFileSync(
  path.join(__dirname, '..', 'components', 'logbookStepper', 'LogbookStepper.jsx'), 'utf8');
ok(/THE IDENTITY-FIELD EXCEPTION/.test(CHROME),
  'the stepper names what kind of exception this is');
ok(/THE RULE, unchanged/.test(CHROME) && /THE TEST FOR A FUTURE CALLER/.test(CHROME),
  'and gives a future caller a test rather than a precedent');
ok(/incomplete step MARKS and never GATES/.test(CHROME),
  'the rule it is an exception TO is still stated at the same place');

// ── 4. THE PORT CARRIED THE REST ────────────────────────────────────────────
console.log('\n-- what the port had to carry --');

for (const [needle, label] of [
  ['LogbookStepper', 'uses the shared stepper'],
  ['submitDisabled={!isAffirmedSignature(cpSignature)}',
    'an UNAFFIRMED submit is UNREACHABLE (immediate type)'],
  ['gateCopy', 'gateCopy — the server never renders its own English'],
  ['recordFinalizeError', 'a foreground refusal leaves the durable banner'],
  ['freezeIfImmediate', 'the signature is the freeze'],
  ['markPending', 'the draft lifecycle'],
  ['TimeField', 'a time picker for meeting_time'],
  ["useT('toolboxTalk')", 'copy comes from i18n'],
]) {
  ok(SCREEN.includes(needle), label);
}
// CODE ONLY. The screen's own docstring explains why the photo machinery was
// not carried, and asserting against raw source matched that sentence — the
// self-referential shape this project has hit before.
const SCREEN_CODE = SCREEN
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');
ok(!/persistPhoto|compressUnderCap/.test(SCREEN_CODE),
  'no photo machinery — this form has no camera, so carrying it would be dead weight');
ok(!/Save Draft|saveDraft/.test(SCREEN), 'no Save Draft button — the stepper autosaves');
ok(!/¿|¡|á|é|í|ó|ú|ñ/.test(SCREEN), 'no Spanish — a logbook is an English record');

// The 24 topic labels must stay OUT of i18n: the filed PDF prints them.
const en = fs.readFileSync(path.join(FRONTEND, 'src', 'i18n', 'en.js'), 'utf8');
ok(!en.includes('Hard Hats') && !en.includes('Ladder Safety'),
  'topic labels live in the model, not i18n — the PDF prints the same strings');
// 21, not 22: 'covid19' was removed by ruling (device round 4, finding 9).
ok(M.ALL_TOPIC_KEYS.length === 21,
  `all topic keys are enumerated (got ${M.ALL_TOPIC_KEYS.length})`);
ok(!M.ALL_TOPIC_KEYS.includes('covid19'), 'covid19 is gone from the picker');
// HISTORICAL RECORDS ARE NOT REWRITTEN. The PDF prints whichever checked_topics
// keys are true rather than looking them up here, so a filed talk that carries
// covid19 still renders it. Removing a chip must not edit the past.
// HISTORICAL RECORDS ARE NOT REWRITTEN, and the sheet proves it rather than
// the source. This asserted the branch's comprehension `for k, v in
// topics.items() if v`; the branch is deleted and `toggle_list` is the rule.
//
// THE CLAIM IS THE WHOLE POINT OF THE RULING: removing a chip from the picker
// must not edit the past. A filed talk carrying `covid19` still prints it.
ok(RK.FORMATTERS.includes('for k, val in v.items() if val'),
  'the renderer no longer prints whichever stored topics are true, so a '
  + 'filed talk that carries covid19 would silently lose it');
{
  const decl = RK.declaration('toolbox_talk');
  ok(/"formatter": "toggle_list"/.test(decl),
    'the Topics Covered section is not bound to toggle_list, so the stored '
    + 'keys are no longer what the sheet prints');
  // NOT `!/covid19/`. The declaration's own note explains why the label set
  // cannot be adopted -- because `covid19` was removed by ruling and filed
  // records still carry it true -- so the word is IN the comment, and an
  // assertion banning it was matching the documentation of the rule instead
  // of the rule. Written down rather than quietly repaired: that is the trap
  // `tests/source_text.py` exists for, and it caught this one in the same
  // session it was written about.
  //
  // THE RULE IS THAT NO LABEL SET IS NAMED. A `labels:` binding would
  // enumerate today's 21 topics and drop any key not on the list from the
  // records that carry it.
  const topics = decl.slice(decl.indexOf('"title": "Topics Covered"'));
  ok(!/"labels":/.test(topics.slice(0, 400)),
    'the Topics Covered section names a label set, so a filed talk carrying '
    + 'a retired key would lose it');
}

// One key from each group, taken FROM the model so the fixture cannot drift
// away from the groups it is meant to satisfy.
const FULL_TOPICS = Object.fromEntries(
  M.TOPIC_GROUPS.map((g) => [M.TOPICS[g][0].key, true]),
);

// ── 5. The step pips ────────────────────────────────────────────────────────
console.log('\n-- the pips mark, they never gate --');
ok(JSON.stringify(M.incompleteSteps({
  location: '', performedBy: '', checkedTopics: {}, attendees: [], cpSignature: '',
})) === '[1,2,3,4]', 'an untouched talk marks all four steps');
// STEP 1 NOW NEEDS ALL FIVE — it is the one gated step, so the pip and the
// gate must agree about what "complete" means or the CP is marked incomplete
// on a step the button let him leave.
ok(JSON.stringify(M.incompleteSteps({
  location: 'Gate', companyName: 'AAZ', typeOfWork: 'Demo',
  meetingTime: '07:30 AM', performedBy: 'CP', checkedTopics: FULL_TOPICS,
  attendees: [{ name: 'W' }], cpSignature: 'sig',
})) === '[]', 'a complete, signed talk marks none');
// AND STEP 2 IS NOW PER TAB. The fixture above used to be `{ hard_hats: true }`
// — ONE tick, and the pip read complete. It reads incomplete now, and nothing
// else about the talk changed.
ok(JSON.stringify(M.incompleteSteps({
  location: 'Gate', companyName: 'AAZ', typeOfWork: 'Demo',
  meetingTime: '07:30 AM', performedBy: 'CP', checkedTopics: { hard_hats: true },
  attendees: [{ name: 'W' }], cpSignature: 'sig',
})) === '[2]', 'one tick in one tab leaves step 2 incomplete and nothing else');
ok(M.incompleteSteps({
  location: 'Gate', companyName: '', typeOfWork: 'Demo',
  meetingTime: '07:30 AM', performedBy: 'CP', checkedTopics: { hard_hats: true },
  attendees: [{ name: 'W' }], cpSignature: 'sig',
}).includes(1), 'one empty step-1 field marks step 1');
ok(M.topicCount({ hard_hats: true, gloves: false }) === 1, 'an unticked topic is not counted');
ok(M.namedAttendees([{ name: '' }, { name: 'W' }]).length === 1,
  'a nameless row is not an attendee — the same rule the renderer drops it by');

console.log('\n-- an attendee with no name is not an attendee --');
{
  // BOTH RENDERERS ALREADY DROP ONE, so the row could only ever reach the
  // STORED record — an auditor reading the collection and an inspector reading
  // the PDF saw different sheets, and only the first showed the row. And it is
  // not blank: `signed` is the CP's Present mark and `gate_confirmed` is the
  // worker's own tap at the turnstile.
  const rows = [
    { ...M.EMPTY_ATTENDEE(), name: 'Wilmer Carrillo', company: 'AAZ' },
    { ...M.EMPTY_ATTENDEE(), company: 'AAZ', signed: true, gate_confirmed: true },
    M.EMPTY_ATTENDEE(),
    { ...M.EMPTY_ATTENDEE(), title: 'Laborer' },
  ];
  const reported = M.unnamedAttendees(rows);
  ok(reported.length === 2, 'both touched-but-nameless rows are reported');
  ok(reported[0].row === 2 && reported[1].row === 4,
    'by their 1-based position, which is how they read on screen');
  ok(reported[0].marked === true,
    'and the one carrying ticks says so — that is what made it worse than blank');
  ok(!reported.some((u) => u.row === 3),
    'the untouched seed is NOT reported — dropped silently, as always');
  ok(M.unnamedAttendees([rows[0]]).length === 0,
    'a clean roster reports nothing and the CP is never stopped');
}
{
  const attendees = [
    { ...M.EMPTY_ATTENDEE(), name: 'Wilmer Carrillo' },
    { ...M.EMPTY_ATTENDEE(), company: 'AAZ', signed: true },
  ];
  const draft = M.draftBody({ attendees });
  ok(draft.attendees.length === 2,
    'a DRAFT keeps both — a half-typed row is ordinary work during the talk');
  const filed = M.draftBody({ attendees, forFiling: true });
  ok(filed.attendees.length === 1 && filed.attendees[0].name === 'Wilmer Carrillo',
    'FILING keeps only the named row, so the stored record cannot hold a row '
    + 'the filed record will not print');
  ok(!filed.attendees.some((a) => a.signed && !a.name),
    'and the Present mark against nobody goes with it');
}
{
  const screen = SCREEN.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
  ok(/unnamedAttendees\(attendees\)/.test(screen),
    'the screen names the rows before they go');
  ok(screen.indexOf('unnamedAttendees(attendees)')
     > screen.indexOf('const handleSubmitAndSign'),
    'at SUBMIT, not on Next — a half-typed row must not block a step');
  ok(/forFiling: filing/.test(screen),
    'and the payload is trimmed on a submit only');
}



// ── the topic tabs ──────────────────────────────────────────────────────────
console.log('\n-- a talk has to touch every subject, not five boxes in one --');


ok(M.emptyTopicGroups(FULL_TOPICS).length === 0,
  'one tick in every tab leaves nothing outstanding');
ok(M.emptyTopicGroups({}).length === M.TOPIC_GROUPS.length,
  'an untouched talk owes every tab');

// THE DEFECT, NAMED. Every PPE box ticked and nothing else — the old gate
// counted five and passed.
const ALL_PPE = Object.fromEntries(M.TOPICS.PPE.map((t) => [t.key, true]));
ok(M.topicCount(ALL_PPE) === M.TOPICS.PPE.length,
  'the total the old gate read is genuinely non-zero');
{
  const owed = M.emptyTopicGroups(ALL_PPE);
  ok(owed.length === M.TOPIC_GROUPS.length - 1,
    'five PPE ticks still owe every other tab');
  ok(!owed.includes('PPE') && owed.includes('Fall Protection')
    && owed.includes('Hazards') && owed.includes('Equipment')
    && owed.includes('Public Safety'),
    'and it names them: height, hazards, equipment, the public');
}

// The gate reads TRUE, not truthy — a stored `false` or a string is not a tick.
ok(M.emptyTopicGroups({ ...FULL_TOPICS, hard_hats: false }).includes('PPE'),
  'un-ticking the only PPE box puts PPE back on the list');
ok(M.emptyTopicGroups(
  Object.fromEntries(M.TOPIC_GROUPS.map((g) => [M.TOPICS[g][0].key, 'yes'])),
).length === M.TOPIC_GROUPS.length, 'a non-boolean is not a tick');

// Any key in the group satisfies it, not just the first.
ok(!M.emptyTopicGroups({ slopes: true }).includes('Fall Protection'),
  'the LAST topic in a tab satisfies that tab');

// Garbage in.
[null, undefined, 'x', 7].forEach((bad) => {
  ok(M.emptyTopicGroups(bad).length === M.TOPIC_GROUPS.length,
    `a ${String(bad)} payload owes every tab rather than throwing`);
});

// A retired key cannot satisfy a tab. covid19 was removed from PPE and filed
// records still carry it — it must not count as PPE coverage on a NEW talk.
ok(M.emptyTopicGroups({ covid19: true }).includes('PPE'),
  'a retired key does not tick its old tab');

// ── the screen files nothing a tab is missing from ─────────────────────────
{
  const scr = fs.readFileSync(
    path.join(__dirname, '..', '..', 'app', 'logbooks', 'toolbox_talk.jsx'), 'utf8');
  const body = scr.slice(scr.indexOf('const handleSubmitAndSign'),
    scr.indexOf('setSigning(true);'));
  ok(body.includes('emptyTopicGroups(checkedTopics)'),
    'the submit handler asks the model, it does not re-implement the rule');
  ok(/bareGroups\.length > 0[\s\S]{0,220}return;/.test(body),
    'and it RETURNS rather than falling through to the signature');
  ok(/bareGroups\.length > 0[\s\S]{0,120}setStep\(2\)/.test(body),
    'sending him back to the topics step, not refusing at the signature');
  // AT SUBMIT, NOT ON NEXT. He works down the tabs while the talk is
  // happening; step 1 is the only gated step and this must not become a second.
  ok(!/nextDisabled=\{[^}]*bareGroups/.test(scr)
    && !/nextDisabled=\{[^}]*emptyTopicGroups/.test(scr),
    'Next is NOT gated on the topics step');
  ok(/nextDisabled=\{step === 1 && missingStep1\.length > 0\}/.test(scr),
    'step 1 remains the only gated step');
}

console.log(`\n${passed} passed, ${failed} failed`);
if (failed > 0) process.exit(1);
console.log('ALL PASSED');