// Run: node src/utils/readingProgress.test.cjs
// One bar from the tap on Upload to the last result: the server's words, share and range turned into words, the
// same on Files and on Takeoff & Model, nothing made up on the phone, and a reading that STOPPED said so.
// Control before 2026-12-24: progressView is missing, and each screen had its own bar or none.
const fs = require('fs');
const path = require('path');
const { loadEsm } = require('./esmHarness.cjs');
const ROOT = path.join(__dirname, '..', '..');
const read = (p) => fs.readFileSync(path.join(ROOT, p), 'utf8');

let pass = 0, fail = 0;
function ok(cond, label) {
  if (cond) { pass++; console.log(`  PASS  ${label}`); } else { fail++; console.log(`  FAIL  ${label}`); }
}

const R = loadEsm('src/utils/readingProgress.js');
const P = loadEsm('src/utils/planTools.js');

const S = loadEsm('src/utils/setSending.js');

// ── the time, as a range, in words ───────────────────────────────────────────
const W = R.rangeWords;
ok(W(3000, 4200) === 'about 50 minutes to 1 hour 10', 'the owner\'s own example');
ok(W(1200, 1800) === 'about 20 to 30 minutes' && W(1230, 1790) === 'about 20 to 30 minutes', 'minutes: the low end rounds down, the high end up');
ok(W(185, 400) === 'about 3 to 7 minutes' && W(30, 80) === 'about a minute' && W(600, 600) === 'about 10 minutes', 'under ten minutes to the minute; a minute or less is "about a minute"');
ok(W(500, 1500) === 'about 8 to 25 minutes', 'each end by its own size');
ok(W(3600, 5400) === 'about 1 hour to 1 hour 30' && W(4200, 6000) === 'about 1 hour 10 to 1 hour 40', 'over an hour');
ok(W(7200, 10800) === 'about 2 to 3 hours' && W(3600, 7200) === 'about 1 to 2 hours' && W(7200, 7200) === 'about 2 hours', 'whole hours');
ok(W(3000, 3600) === 'about 50 minutes to 1 hour' && W(60, 7200) === 'about 1 minute to 2 hours', 'the hour itself; one minute is singular');
ok(W(30000, 40000) === 'about 8 hours to 11 hours 30', 'many hours: to the half hour');
ok(W(86500, 87600) === 'about 24 to 25 hours', 'a day away: to the hour');
ok(W(null, 100) === '' && W(100, 50) === '' && W(NaN, NaN) === '' && W(-1, 5) === '', 'no range, no words');
let never = true;
for (let i = 0; i < 20000; i += 1) {
  const lo = Math.random() * 20000; const hi = lo * (1 + Math.random() * 2) + 1;
  const w = W(lo, hi);
  const toMin = (t) => { const m = /(?:(\d+) hours?)?(?: ?(\d+)(?: minutes?)?)?$/.exec(t.trim()); return (Number(m[1]) || 0) * 60 + (Number(m[2]) || 0); };
  const body = w.replace(/^about /, '');
  if (body === 'a minute') continue;
  const [x, y] = body.includes(' to ') ? body.split(' to ') : [body, body];
  const b = toMin(y);
  const a = /minute|hour/.test(x) ? toMin(x) : Number(x) * (/hour/.test(y) ? 60 : 1);
  if (a * 60 > lo + 60 || b * 60 < hi - 0.001 || a > b) { never = false; console.log(lo, hi, w, a, b); break; }
}
ok(never, 'over 20,000 ranges the words never leave out any of the range');

// ── the clock on the wall ────────────────────────────────────────────────────
const at = (d, h, m, s = 0) => new Date(2027, 2, d, h, m, s).toISOString();     // March 2027; the 1st is a Monday
const B = (a, b, now) => R.betweenWords(a, b, now);
ok(B(at(1, 15, 42), at(1, 16, 3), at(1, 15, 0)) === 'between 3:40 and 4:05 PM', 'rounded outwards to five minutes');
ok(B(at(1, 11, 42), at(1, 12, 13), at(1, 11, 0)) === 'between 11:40 AM and 12:15 PM', 'across noon both halves are named');
ok(B(at(2, 0, 10), at(2, 0, 40), at(1, 23, 0)) === 'tomorrow between 12:10 and 12:40 AM', 'after midnight is tomorrow');
ok(B(at(1, 23, 40), at(2, 0, 20), at(1, 23, 0)) === 'between 11:40 PM and 12:20 AM tomorrow', 'across midnight');
ok(B(at(3, 9, 0), at(3, 9, 30), at(1, 23, 0)) === 'on Wednesday between 9:00 and 9:30 AM', 'a later day by its name');
ok(B(at(1, 15, 1, 5), at(1, 15, 1, 40), at(1, 15, 0)) === 'at about 3:01 PM' && B(null, at(1, 1, 1), at(1, 1, 0)) === '' && B('x', 'y', 'z') === '', 'a minute is one time; no times, no words');

// ── what the block draws ─────────────────────────────────────────────────────
const RUN = {
  run_id: 'r', state: 'working', bar: 0.4299, step: 'sheets', words: 'Reading every sheet', detail: '41 of 109 sheets read',
  server_time: at(1, 15, 0), ready_from: at(1, 15, 50), ready_to: at(1, 16, 10), rough: false, asleep: false, reads_after: true,
  notes: [{ words: '1 more drawing file was added, so there is more to read.', at: at(1, 14, 31) }],
  steps: [{ key: 'send', words: 'Sending the files', state: 'done' }, { key: 'sheets', words: 'Reading every sheet', state: 'now' }, { key: 'plans', words: 'Reading the floor plans', state: 'next' }],
  parts: [{ key: 'sheets', words: 'Every sheet, to look at and search', ready: true, ready_from: null, ready_to: null },
    { key: 'results', words: 'The lists, the 3D building and the problems to check', ready: false, ready_from: at(1, 15, 45), ready_to: at(1, 16, 5) }],
};
const v = R.progressView(RUN, 'Tower');
ok(v.pct === 42 && v.title === 'Reading the drawings for Tower' && v.words === 'Reading every sheet' && v.detail === '41 of 109 sheets read', 'the step and the work in the server\'s words, the share rounded down');
ok(v.timeLine === 'About 50 minutes to 1 hour 10 left' && v.clockLine === 'Everything should be ready between 3:50 and 4:10 PM.', 'the range left and the time on the clock');
ok(v.notes[0].at === '2:31 PM' && /more to read/.test(v.notes[0].words), 'why it moved, and when');
ok(v.parts[0].line === 'Ready. You can open it now.' && v.parts[1].line === 'Ready between 3:45 and 4:05 PM', 'each result: ready to open, or when it will be');
ok(/You can leave/.test(v.leaveLine) && /Keep this screen open/.test(R.progressView({ ...RUN, step: 'send' }, '', true).leaveLine), 'you can leave, except while your own files are being sent');
{ // files are read while others are still being sent: the step is not "send", and nobody may leave
  const here = R.progressView({ ...RUN, sending: true }, '', true).leaveLine;
  const elsewhere = R.progressView({ ...RUN, sending: true }).leaveLine;
  ok(!/You can leave this screen/.test(here + elsewhere) && /Keep this screen open/.test(here) && /Keep the screen that sends them open/.test(elsewhere), 'while files are still being sent no screen says you can leave');
}
ok(R.progressView({ ...RUN, rough: true }).roughLine !== '' && v.roughLine === '', 'an early wide range says it is a first estimate');
ok(R.progressView({ ...RUN, bar: 1 }).pct === 99 && R.progressView({ ...RUN, bar: -1 }).pct === 0 && R.progressView({ ...RUN, bar: undefined }).pct === null, 'never full while work goes on, never below nothing, unknown is not 0');
const asleep = R.progressView({ ...RUN, asleep: true, asleep_words: 'The server is starting again. Nothing is lost; the work goes on by itself.' });
ok(asleep.timeLine === '' && asleep.clockLine === '' && /Nothing is lost/.test(asleep.asleepLine) && asleep.pct === 42 && asleep.parts[1].line === 'Not ready yet.', 'the server is starting: the bar stands, no time is promised, and it is said');
const waits = R.progressView({ ...RUN, state: 'waiting', words: 'Waiting for 1 file', ready_from: null, ready_to: null });
ok(waits.live && waits.timeLine === '' && waits.leaveLine === '' && waits.steps.every((s) => s.state !== 'now'), 'waiting for a person: no time, nothing spins');
{ // a file did not arrive: the floor plans wait for a person, so no end is promised and nobody is sent away
  const held = { ...RUN, ready_from: null, ready_to: null, step: 'send', needs_you: 'S.pdf did not arrive. The floor plans are not read until you send it again, or read the drawings that are here.',
    parts: [{ ...RUN.parts[1], key: 'sheets', words: 'Every sheet' }, { ...RUN.parts[1], ready_from: null, ready_to: null, waits: true }] };
  const h2 = R.progressView(held);
  ok(h2.needsLine === held.needs_you && h2.timeLine === '' && h2.clockLine === '' && h2.leaveLine === '', 'a missing file: what to do is said, no time, no "you can leave", no "files are still being sent"');
  ok(/^Ready between/.test(h2.parts[0].line) && h2.parts[1].line === 'Waits until every file is here.', 'the sheets that are here have their time, the results wait');
  ok(R.progressView(RUN).needsLine === '' && R.progressView({ ...held, state: 'waiting' }).needsLine === '' && R.progressView({ ...held, state: 'waiting' }).leaveLine === '', 'said once: a run that only waits has its own words');
  ok(/Keep this screen open/.test(R.progressView(held, '', true).leaveLine), 'while it is sent again from here the screen stays open');
}
const done = R.progressView({ ...RUN, state: 'done', bar: 1, ready_from: null, ready_to: null }, 'Tower');
ok(done.pct === 100 && done.title === 'The drawings for Tower are ready' && !done.live, 'done is 100 and says so');
ok(R.progressView(null).words === 'Getting started' && R.progressView({ state: 'stopped', words: 'x' }).pct === null && R.progressView({ state: 'working' }).timeLine === 'We will say how long it takes in a moment.', 'nothing known: no number is made up');
ok(R.partWhen(RUN, 'results') === 'Ready between 3:45 and 4:05 PM' && R.partWhen(RUN, 'sheets') === '' && R.partWhen({ ...RUN, state: 'done' }, 'results') === '' && R.partWhen(null, 'x') === '', 'a tile that is not ready says when');
ok(R.isLive(RUN) && !R.isLive({ state: 'done' }) && !R.isLive(null)
  && R.justEnded({ state: 'done', ended_at: at(1, 14, 0), server_time: at(1, 15, 0) }) && !R.justEnded({ state: 'done', ended_at: at(1, 14, 0), server_time: at(3, 15, 0) }) && !R.justEnded(RUN), 'what goes on, and what ended today');

// ── a reading that stopped ───────────────────────────────────────────────────
const stoppedStatus = { running: false, rows: 5, last_written_at: '2026-12-15T10:00:00Z',
  last_result: { result: 'unknown', interrupted: true, stopped_at: '2026-12-17T22:31:30Z', started_at: '2026-12-17T22:16:00Z' }, reindex_in_flight: [] };
const d = P.describePlanReading(stoppedStatus);
ok(d.interrupted === true && d.running === false && d.failedLast === true, 'the reading reports itself stopped, and not running');
const h = P.readingHero({ load: 'ok', reading: d, mayRun: true, online: true });
ok(h.kind === 'failed' && h.title === 'The reading stopped' && h.button.label === 'Start again' && h.button.action === 'run' && !h.button.disabled,
  'stopped: a plain title and a button to start again');
ok(/server was restarted/.test(h.body) && /\d:\d\d/.test(h.body) && /from the reading before/.test(h.body) && /read the drawings again/.test(h.body),
  'stopped: says why, when it was last seen, that the old lists stand, and what to do');
const hNone = P.readingHero({ load: 'ok', reading: P.describePlanReading({ ...stoppedStatus, rows: 0, last_written_at: null }), mayRun: true, online: true });
ok(hNone.kind === 'failed' && !/from the reading before/.test(hNone.body), 'stopped with nothing read before: no claim of old lists');
ok(P.readingHero({ load: 'ok', reading: d, mayRun: false, online: true }).button === null, 'stopped, and the person may not run it: no button, who to ask');
ok(P.describePlanReading({ running: true, last_result: { result: 'running' } }).interrupted === false
  && P.describePlanReading({ running: false, last_result: { result: 'ok', ended_at: '2026-12-15T10:40:00Z' } }).interrupted === false
  && P.describePlanReading(null).interrupted === false, 'a running reading, a finished one and none are not "stopped"');
ok(P.describePlanReading({ running: true, last_result: { result: 'unknown', interrupted: true } }).interrupted === false,
  'a reading that is running again is not shown as stopped');

// ── the screens: one block, one source ───────────────────────────────────────
const screen = read('app/projects/[id]/plan-tools.jsx');
const files = read('app/projects/[id]/files.jsx');
const comp = read('src/components/ReadingProgress.jsx');
const hook = read('src/hooks/useSetRun.js');
ok((screen.match(/<ReadingProgress /g) || []).length === 1 && /<ReadingProgress run=\{setRun\.run\}/.test(screen)
  && (files.match(/<ReadingProgress /g) || []).length === 1 && /<ReadingProgress run=\{setRun\.run\}/.test(files), 'Files and Takeoff & Model draw the same block from the same answer');
ok(!/progressbar/.test(screen) && !/progress_bar|sheets_done/.test(screen + comp + hook) && !/fraction/.test(screen), 'there is no second bar on the screen');
ok(!/setInterval|Date\.now|setTimeout/.test(comp) && !/setInterval|setTimeout/.test(read('src/utils/readingProgress.js')), 'nothing counts down by itself');
ok(/next \? 10000 : 60000/.test(hook) && /asked: true, answers: g\.answers \+ 1 \}\)\);\s*\} catch \(_e\) \{\s*\/\/ asked again\s*if \(mine === seq\.current\) setGot\(\(g\) => \(g\.asked \? g : \{ \.\.\.g, asked: true \}\)\);/.test(hook), 'asked every ten seconds while it goes on, and an answer that does not come changes nothing');
ok(/useReadingWatch\(projectId, allowed, \(\) => reloadReading\(\{ quiet: true \}\)\)/.test(screen) && /TICK_MS = 10000;/.test(read('src/hooks/useReadingWatch.js')), 'a running reading is looked at again every ten seconds');
ok(/useFollow\(readingPart, waiting \|\| answerLost \|\| setRun\.live, useCallback\(\(\) => \{ reloadReading\(\{ quiet: true \}\); \}/.test(screen) && /setInterval\(look, 10000\)/.test(screen), 'and so is one that waits its turn, or whose start got no answer; while the run goes on the results are looked for too');
ok(/view\.needsLine/.test(comp), 'the block draws what a person has to do');
ok(/const reached = fetchState !== 'ok' && !uploading \? setRun\.answers : 0;/.test(files) && /\[reached, filesHere\]/.test(files), 'a list that did not load is asked for again as soon as the server answers, and follows files sent elsewhere');
ok(/if \(wasLive\.current && !setRun\.live\) setDrawingsAsk\(/.test(files), 'when the reading ends, what each drawing says of itself is asked for again');
const A = (o) => R.readAfterChoice({ on: false, choice: null, readBefore: null, asked: false, ...o });
ok(/^Off, because the drawings of this job were read already\./.test(A({ readBefore: true, asked: true }).hint), 'the switch says why it is off by itself');
ok(!A({}).known && !/\boff\b/i.test(A({}).hint) && A({ asked: true }).known && !/\boff\b/i.test(A({ asked: true }).hint), 'while nothing is known the switch is not drawn and nothing says Off');
ok(/^Off: every sheet is kept/.test(A({ choice: false }).hint) && A({ choice: false }).known && /made by themselves/.test(A({ on: true }).hint), 'what a person chose is said');
ok(/readWords\.known \? \(\s*<Switch/.test(files) && /\{readWords\.hint\}/.test(files) && !/'Off/.test(files), 'the Files screen draws exactly that');
const noEnd = R.progressView({ state: 'working', bar: 0.3, words: 'Waiting for the reading service', no_end: true, detail: 'The reading service is busy. We keep trying. We cannot say yet when it will be ready.' });
ok(noEnd.timeLine === '' && noEnd.clockLine === '' && /cannot say yet/.test(noEnd.detail), 'nobody knows when the service is back: no time, and no promise of one "in a moment"');
const D = loadEsm('src/utils/drawingFiles.js');
const N = D.notInNumbers({ failed_count: 1, not_in_numbers: { words: 'BAD.pdf could not be read. It is not in these numbers.', gaps: true } });
ok(N.words === 'BAD.pdf could not be read. It is not in these numbers.' && N.gaps, 'Takeoff & Model names what is missing in the words of the bar');
ok(D.notInNumbers({ failed_count: 2 }).gaps && D.notInNumbers(null).words === '' && !D.notInNumbers({ not_in_numbers: { words: '', gaps: false } }).gaps, 'an older server is still understood; nothing missing says nothing');
ok(/file\.in_use \?/.test(read('src/components/DrawingFiles.jsx')), 'the file that is used says so');
const sizes = [...comp.matchAll(/fontSize: (\d+)/g)].map((m) => Number(m[1]));
ok(sizes.length >= 6 && Math.min(...sizes) >= 16, `no word in the progress block is under 16 points (smallest: ${Math.min(...sizes)})`);
ok(/accessibilityRole="progressbar"/.test(comp) && /accessibilityLiveRegion="polite"/.test(comp), 'the bar is a progress bar for a screen reader, and the words are announced politely');
ok(/useTheme\(\)/.test(comp) && !/#[0-9a-fA-F]{3,8}\b/.test(comp), 'it takes its colours from the theme (light and dark), none pinned');
const BANNED = /\b(track|registration|residual|sigma|sensitivity|refused|verified|modelled|inconsisten\w*|glyphs?|stage|tolerance|post-CO|filed set|index\w*|queue\w*|worker\w*)\b|\bpass(ed|es)?\b|\bfail(ed|s|ure)?\b|accurate|guarantee|\bETA\b/i;
// every word the server can put on the bar (backend/lib/plan_set_run.py and server._set_run_step) is held to the same rule
const py = read('../backend/lib/plan_set_run.py');
const server = read('../backend/server.py');
const step = server.slice(server.indexOf('async def _set_run_step('), server.indexOf('async def _set_runs_tick('));
const said = [...py.slice(py.indexOf('STEPS = ('), py.indexOf('STEP_OF =')).matchAll(/\("\w+", "([^"]+)"/g), ...py.slice(py.indexOf('STEPS = (')).replace(/"""[\s\S]*?"""/g, '').matchAll(/"([A-Z][^"{}]{12,})"/g), ...step.replace(/"""[\s\S]*?"""/, '').matchAll(/"([A-Z][^"{}]{12,})"/g)].map((m) => m[1]);
ok(said.length > 25 && said.every((x) => !BANNED.test(x)), `none of the server's words is jargon: ${said.find((x) => BANNED.test(x)) || `clean (${said.length})`}`);
const everyWord = [v, asleep, waits, done, R.progressView(null), R.progressView({ ...RUN, rough: true })].flatMap((x) => [x.title, x.timeLine, x.clockLine, x.roughLine, x.leaveLine, ...x.parts.map((p) => p.line)])
  .concat(h.title, h.body, h.button.label, hNone.body).join('\n');
ok(!BANNED.test(everyWord), `none of its words is jargon: ${(everyWord.match(BANNED) || ['clean'])[0]}`);

// ── what the server is told while files are sent ─────────────────────────────
(async () => {
  const told = [];
  let t = 0;
  const a = { name: 'AR.pdf', size: 1000 };
  const b = { name: 'ST.pdf', file: { size: 500 } };
  const send = S.createSending([a, b], async (x) => { told.push(x); }, { readAfter: true, now: () => t });
  await send.begin();
  ok(told.length === 1 && told[0].read_after === true && told[0].files.length === 2 && told[0].files[1].size === 500 && told[0].files.every((f) => f.sent === 0 && !f.over), 'before the first file the whole list is known');
  t = 1000; await send.sent(a, 400);
  t = 2000; await send.sent(a, 1080);
  ok(told.length === 1, 'not more often than every five seconds');
  t = 5000; await send.sent(b, 10);
  ok(told.length === 2 && told[1].files[0].sent === 1000 && told[1].files[1].sent === 10, 'bytes sent, never more than the file');
  await send.failed(b);
  ok(told.length === 3 && told[2].files[1].over === true, 'a file that did not go is said at once');
  const bad = S.createSending([a], async () => { throw new Error('404'); });
  await bad.begin(); await bad.failed(a);
  const none = []; await S.createSending([], async (x) => none.push(x)).begin();
  ok(none.length === 0, 'a server that does not know this never stops an upload; nothing to send, nothing said');
  ok(/await sending\.begin\(\);/.test(files) && /await sending\.failed\(file\);\s*throw error;/.test(files) && /clearInterval\(alive\)/.test(files), 'the Files screen says it, passes the error on, and stops the timer');
  ok(/setRun\.readBefore === false/.test(files) && /canRunPlanReading\(user\)/.test(files), 'reading by itself is on by default only for a job never read, and only for who may start one');

  // while files are sent: this screen knows it is the one that sends, the list fills as they come in, and it is never called empty
  ok(/<ReadingProgress run=\{setRun\.run\} job=\{project\?\.name\} sending=\{uploading\}/.test(files) && /progressView\(run, job, sending\)/.test(comp), 'the sending screen says to keep it open');
  ok(/fetchFiles\(\{ quiet: true \}\);\s*\/\/[^\n]*\n\s*if \(got\?\.read\?\.state/.test(files), 'each file is in the list as soon as it is there');
  ok(/files\.length === 0 && \(uploading \|\| setRun\.live\)\) \? null/.test(files), '"No Files Yet" is never said while files are sent or read');
  ok(/!downloadsReady && !\(comingWhen && isOnline && !cardQ\.canOpen\)/.test(screen), 'the Quantities card says one time, not two');

  // two files of one name, told apart by the id each upload carries; and a file that has none
  const ids = [];
  const twin = [{ name: 'plan.pdf', size: 5, lastModified: 1 }, { name: 'plan.pdf', size: 5, lastModified: 2 }, { name: 'x.pdf', size: 5 }];
  const U = loadEsm('src/utils/uploadIdentity.js');
  await S.createSending(twin, async (x) => ids.push(...x.files.map((f) => f.id)), { idOf: (f) => U.sameIdFor('p', f) }).begin();
  ok(ids[0] && ids[1] && ids[0] !== ids[1] && ids[2] === undefined, 'each chosen file is told by its own id');
  ok(ids[0] === U.uploadIdFor('p', twin[0]), 'the id told before is the id the upload carries');
  ok(/readsAlready = setRun\.live && !!setRun\.run\.reads_after/.test(files) && /disabled=\{uploading \|\| readsAlready\}/.test(files), 'files added to a run that reads its drawings are read with them');

  // ready, but not all of it: the server names it and the screen does not say "are ready"
  const short = R.progressView({ state: 'done', gaps: true, bar: 1, words: 'Ready, but ST.pdf could not be read', detail: 'ST.pdf could not be read. It is not in these numbers.' }, 'Tower');
  ok(short.gaps && short.title === 'Ready, but ST.pdf could not be read' && /ST\.pdf/.test(short.detail) && short.pct === 100, 'a file that could not be read is in the title');
  ok(!R.progressView({ state: 'done', bar: 1 }, 'Tower').gaps && R.progressView({ state: 'done', bar: 1 }, 'Tower').title === 'The drawings for Tower are ready', 'everything there: ready');

  // the picture questions: "nothing to ask" only when the reading that makes them is over
  const qs = read('app/projects/[id]/plan-questions.jsx');
  ok(/else if \(!making\) cards\.push\(setRun\.readBefore === false \? NOT_READ_YET : \{ \.\.\.NOTHING_TO_ASK, done: true \}\)/.test(qs)
    && /making && data\.state === 'none' \? <ReadingProgress run=\{setRun\.run\} \/>/.test(qs), 'while the drawings are read the questions screen shows the bar, not "nothing to ask"');

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
